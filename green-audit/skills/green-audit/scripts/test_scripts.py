#!/usr/bin/env python3
"""Self-check de scan.py + score.py sur deux dépôts factices. Usage : python3 test_scripts.py"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent


def run(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout


def make_repo(path, files):
    path.mkdir(parents=True)
    for name, content in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(content)
    run("git", "init", "-q", cwd=path)
    run("git", "add", "-A", cwd=path)
    run("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init", cwd=path)


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    make_repo(tmp / "repos/api", {
        "package.json": json.dumps({"name": "api", "dependencies": {"express": "4"}, "devDependencies": {"jest": "29"}}),
        "src/app.js": "const express = require('express')\n",
        "src/app.test.js": "test('x', () => {})\n",
        "node_modules/x/index.js": "x\n",
        ".github/workflows/ci.yml": "on: push\n",
        "Dockerfile": "FROM node\n",
    })
    make_repo(tmp / "repos/svc", {
        "pyproject.toml": '[project]\ndependencies = ["fastapi>=0.1", "flask-cors"]\n',
        "uv.lock": "",
        "main.py": "import fastapi\n",
    })
    (tmp / "repos/empty").mkdir()
    run("git", "init", "-q", cwd=tmp / "repos/empty")
    out = tmp / "out"
    run(sys.executable, HERE / "scan.py", tmp / "repos", "--out", out)

    api = json.loads((out / "api/profile.json").read_text())
    assert api["project_types"] == ["api"], api["project_types"]
    assert api["specialists"] == ["green-github-actions", "green-docker", "green-node", "nodejs-testing-audit"], api["specialists"]
    assert "node_modules" not in json.dumps(api["languages"]) and api["languages"]["JavaScript"] == 2
    notes = {c["rule"]: c["note"] for c in json.loads((out / "api/findings/repo-hygiene.json").read_text())["checks"]}
    assert notes == {"REPO-01": 0, "REPO-02": 2, "REPO-03": 0, "REPO-04": 2}, notes

    svc = json.loads((out / "svc/profile.json").read_text())
    assert svc["frameworks"] == ["fastapi"], svc["frameworks"]  # flask-cors ne doit pas donner flask
    assert svc["project_types"] == ["api"] and svc["specialists"] == ["green-python"], svc

    # Un spécialiste factice : ci = [2, 2, 1] → 83.3 ; repo = [0, 2, 0, 2] → 50 ; poids api : repo 10, ci 20
    (out / "api/findings/green-github-actions.json").write_text(json.dumps({"repo": "api", "skill": "green-github-actions", "checks": [
        {"rule": "GHA-01", "domain": "ci", "title": "a", "note": 2, "evidence": ["ci.yml:1"]},
        {"rule": "GHA-02", "domain": "ci", "title": "b", "note": 2, "evidence": ["ci.yml:2"]},
        {"rule": "GHA-03", "domain": "ci", "title": "c", "note": 1, "evidence": ["ci.yml:3"], "priority": "P1", "effort": "S"},
        {"rule": "GHA-04", "domain": "ci", "title": "d", "note": 0, "priority": "P1", "effort": "S"},  # sans preuve → NV
    ]}))
    run(sys.executable, HERE / "score.py", out)
    s = json.loads((out / "summary.json").read_text())
    api_s = next(r for r in s["repos"] if r["id"] == "api")
    assert abs(api_s["score"] - 72.2) < 0.05, api_s  # (50×10 + 83.33×20) / 30
    assert api_s["not_covered"] == ["green-docker", "green-node", "nodejs-testing-audit"], api_s
    assert api_s["nv"] == ["GHA-04 d"] and any("sans preuve" in w for w in s["warnings"])
    gains = {c["rule"]: c["gain"] for c in s["actions"] if c["repo"] == "api"}
    assert gains == {"GHA-03": 11.1, "REPO-01": 8.3, "REPO-03": 8.3}, gains  # 1/6×20/30×100 ; 2/8×10/30×100
    assert s["actions"][0]["rule"] == "GHA-03"  # P1 avant P2
    svc_s = next(r for r in s["repos"] if r["id"] == "svc")
    assert next(r for r in s["repos"] if r["id"] == "empty")["score"] is None and s["coverage"] == [1, 5]
    assert svc_s["score"] == 100.0 and s["global_score"] == 86.1, (svc_s, s["global_score"])

print("ok")
