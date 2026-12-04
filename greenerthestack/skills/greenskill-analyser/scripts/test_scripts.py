#!/usr/bin/env python3
"""Self-check de scan.py + score.py (dont les verdicts du juge) sur des dépôts factices. Usage : python3 test_scripts.py"""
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
    audit = tmp / "audit"
    out = audit / "depots"
    run(sys.executable, HERE / "scan.py", tmp / "repos", "--out", out)

    api = json.loads((out / "api/profile.json").read_text())
    assert api["project_types"] == ["api"], api["project_types"]
    assert api["specialists"] == ["green-ci", "green-docker", "greenskill", "green-test-node"], api["specialists"]
    assert "node_modules" not in json.dumps(api["languages"]) and api["languages"]["JavaScript"] == 2
    notes = {c["rule"]: c["note"] for c in json.loads((out / "api/findings/repo-hygiene.json").read_text())["checks"]}
    assert notes == {"REPO-01": 0, "REPO-02": 2, "REPO-03": 0, "REPO-04": 2}, notes

    svc = json.loads((out / "svc/profile.json").read_text())
    assert svc["frameworks"] == ["fastapi"], svc["frameworks"]  # flask-cors ne doit pas donner flask
    assert svc["project_types"] == ["api"] and svc["specialists"] == ["greenskill"], svc

    # Un spécialiste factice : ci = [2, 2, 1] → 83.3 ; repo = [0, 2, 0, 2] → 50 ; poids api : repo 10, ci 20
    (out / "api/findings/green-ci.json").write_text(json.dumps({"repo": "api", "skill": "green-ci", "checks": [
        {"rule": "CI-01", "domain": "ci", "title": "a", "note": 2, "evidence": ["ci.yml:1"]},
        {"rule": "CI-02", "domain": "ci", "title": "b", "note": 2, "evidence": ["ci.yml:2"]},
        {"rule": "CI-03", "domain": "ci", "title": "c", "note": 1, "evidence": ["ci.yml:3"], "priority": "P1", "effort": "S"},
        {"rule": "CI-04", "domain": "ci", "title": "d", "note": 0, "priority": "P1", "effort": "S"},  # sans preuve → NV
    ]}))
    run(sys.executable, HERE / "score.py", audit)
    s = json.loads((audit / "summary.json").read_text())
    api_s = next(r for r in s["repos"] if r["id"] == "api")
    assert abs(api_s["score"] - 72.2) < 0.05, api_s  # (50×10 + 83.33×20) / 30
    assert api_s["not_covered"] == ["green-docker", "greenskill", "green-test-node"], api_s
    assert api_s["nv"] == ["CI-04 d"] and any("sans preuve" in w for w in s["warnings"])
    gains = {c["rule"]: c["gain"] for c in s["actions"] if c["repo"] == "api"}
    assert gains == {"CI-03": 11.1, "REPO-01": 8.3, "REPO-03": 8.3}, gains  # 1/6×20/30×100 ; 2/8×10/30×100
    assert s["actions"][0]["rule"] == "CI-03"  # P1 avant P2
    svc_s = next(r for r in s["repos"] if r["id"] == "svc")
    assert next(r for r in s["repos"] if r["id"] == "empty")["score"] is None and s["coverage"] == [1, 5]
    assert svc_s["score"] == 100.0 and s["global_score"] == 86.1, (svc_s, s["global_score"])

    # verdicts du juge : le code devient le domaine runtime ; un constat de spécialiste Justifié passe à 2
    (audit / "code").mkdir()
    ci = out / "api/findings/green-ci.json"
    (audit / "code/consolide.json").write_text(json.dumps({"constats": [
        {"id": "C-001", "source": "L1+L2", "rules": ["COM-02"], "file": str(tmp / "repos/api/src/app.js"), "line": 1,
         "impact": None, "entries": ["GET /orders"]},
        {"id": "C-002", "source": "L1", "rules": ["JS-04"], "file": str(tmp / "repos/api/src/app.js"), "line": 1,
         "impact": "moyen"},
        {"id": "C-003", "source": "CI", "rules": ["CI-03"], "file": "ci.yml", "line": 3, "spec_file": str(ci), "spec_index": 2}]}))
    (audit / "code/verdicts.json").write_text(json.dumps({
        "C-001": {"verdict": "Gaspillage", "niveau": "local", "raison": "un findOne par ligne", "correction": "$in", "gain": "N+1 → 2"},
        "C-002": {"verdict": "Justifié", "raison": "copie d'un objet de 3 champs"},
        "C-003": {"verdict": "Justifié", "raison": "double run voulu pour les forks"}}))
    run(sys.executable, HERE / "score.py", audit)
    code = {c["rule"]: c for c in json.loads((out / "api/findings/greenskill.json").read_text())["checks"]}
    assert code["COM-02"]["note"] == 0 and code["COM-02"]["evidence"] == ["src/app.js:1"], code["COM-02"]  # L1+L2 : sévère
    assert code["COM-02"]["waste"]["basis"] == "N+1 → 2" and code["JS-04"]["note"] == 2, code  # Justifié : pas de baisse
    assert {c["note"] for r, c in code.items() if r not in ("COM-02",)} == {2} and "PY-01" not in code, code  # fiches du dépôt
    ci3 = json.loads(ci.read_text())["checks"][2]
    assert (ci3["note"], ci3["note_specialiste"]) == (2, 1) and "forks" in ci3["justification"], ci3
    s = json.loads((audit / "summary.json").read_text())
    api_s = next(r for r in s["repos"] if r["id"] == "api")
    assert "greenskill" not in api_s["not_covered"] and "runtime" in api_s["domains"], api_s
    assert [c["rule"] for c in s["actions"] if c["repo"] == "api"][0] == "COM-02", s["actions"]  # P1, plus de CI-03

# toute CI, pas seulement GitHub, va au spécialiste commun green-ci
sys.path.insert(0, str(Path(__file__).parent))
from scan import route  # noqa: E402
bare = {"ecosystems": [], "project_types": [], "containers": {"dockerfiles": [], "compose": []}, "tests": {"js_files": 0},
        "languages": {}, "iac": []}
assert route({**bare, "ci": ["jenkins", "bitbucket"]}) == ["green-ci"] and route({**bare, "ci": []}) == [], route({**bare, "ci": ["jenkins"]})

# instantanés : même ensemble dans un autre ordre ≠ vrai changement ; clés ignorées
from snapshots import compare  # noqa: E402
out = []
compare({"tags": ["a", "b"], "n": 1, "token": "x"}, {"tags": ["b", "a"], "n": 2, "token": "y"}, "", {"token"}, out)
assert out == [".n : 1 → 2", ".tags : même ensemble, ordre différent (2 éléments)"], out
out = []
compare({"l": [{"id": 1, "t": 5}]}, {"l": [{"id": 1, "t": 6}]}, "", {"t"}, out)
assert out == [], out

# tout langage analysé par greenskill (scan.CODE_LANGS) a sa fiche dans le score (sinon : runtime à 100 sans ses règles)
from scan import CODE_LANGS  # noqa: E402
from score import LANG_REF  # noqa: E402
assert CODE_LANGS <= set(LANG_REF), CODE_LANGS - set(LANG_REF)

print("ok")
