#!/usr/bin/env python3
"""greenerthestack · scan : inventaire déterministe d'un ou plusieurs dépôts (stdlib, lecture seule).

Usage : python3 scan.py <chemin> [<chemin> ...] [--out <audit>/depots] [--max-depth N]
Un chemin est un dépôt, ou un dossier parent dont les dépôts (.git) sont cherchés jusqu'à --max-depth niveaux.
Écrit, hors des dépôts audités :
  <out>/index.json                         liste des dépôts
  <out>/<id>/profile.json                  stack, type de projet, spécialistes à lancer
  <out>/<id>/findings/repo-hygiene.json    checks REPO-* (format contract.md)
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

VERSION = "0.1.0"

SKIP_DIRS = {".git", "node_modules", "dist", "build", "out", ".next", ".nuxt", "coverage", "target", ".venv",
             "venv", "__pycache__", ".tox", "vendor", ".terraform", ".gradle", ".idea", ".vscode"}
# ponytail: liste fixe de dossiers générés ; un dist/ voulu (GitHub Action JS) est corrigé à la validation (étape 2)
ARTIFACT_RE = re.compile(r"(?:^|/)(node_modules|dist|build|out|\.next|\.nuxt|coverage|__pycache__|\.venv|venv|"
                         r"target|vendor|\.terraform|\.gradle)/|\.(pyc|class|o)$")
TEST_RE = re.compile(r"(?:^|/)__tests__/|\.(?:test|spec)\.[cm]?[jt]sx?$|(?:^|/)test_[^/]*\.py$|_test\.(?:py|go)$")
JS_EXT = re.compile(r"\.[cm]?[jt]sx?$")
LANGS = {".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript",
         ".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript", ".cts": "TypeScript", ".py": "Python",
         ".go": "Go", ".java": "Java", ".kt": "Kotlin", ".rb": "Ruby", ".php": "PHP", ".cs": "C#", ".rs": "Rust",
         ".swift": "Swift", ".scala": "Scala", ".c": "C", ".h": "C", ".cpp": "C++", ".hpp": "C++", ".dart": "Dart",
         ".vue": "Vue", ".svelte": "Svelte", ".tf": "Terraform", ".sh": "Shell", ".sql": "SQL", ".html": "HTML",
         ".css": "CSS", ".scss": "CSS"}
LARGE_FILE = 5 * 1024 * 1024

ECOSYSTEMS = {  # écosystème : (manifestes, lockfile → gestionnaire)
    "js": ({"package.json"}, {"package-lock.json": "npm", "npm-shrinkwrap.json": "npm", "yarn.lock": "yarn",
                              "pnpm-lock.yaml": "pnpm", "bun.lockb": "bun", "bun.lock": "bun"}),
    # ponytail: requirements.txt compté comme lock même non épinglé ; vérifier les `==` si un spécialiste python le demande
    "python": ({"pyproject.toml", "Pipfile", "setup.py", "requirements.txt"},
               {"poetry.lock": "poetry", "uv.lock": "uv", "Pipfile.lock": "pipenv", "pdm.lock": "pdm",
                "requirements.txt": "pip"}),
    "go": ({"go.mod"}, {"go.sum": "go"}),
    "ruby": ({"Gemfile"}, {"Gemfile.lock": "bundler"}),
    "php": ({"composer.json"}, {"composer.lock": "composer"}),
    "rust": ({"Cargo.toml"}, {"Cargo.lock": "cargo"}),
    "dart": ({"pubspec.yaml"}, {"pubspec.lock": "pub"}),
    "java": ({"pom.xml", "build.gradle", "build.gradle.kts"}, {}),
}
JS_FW = {"express": "express", "fastify": "fastify", "koa": "koa", "@nestjs/core": "nestjs", "@hapi/hapi": "hapi",
         "next": "next", "nuxt": "nuxt", "react": "react", "vue": "vue", "@angular/core": "angular",
         "svelte": "svelte", "@sveltejs/kit": "sveltekit", "vite": "vite", "webpack": "webpack",
         "react-native": "react-native", "electron": "electron", "jest": "jest", "vitest": "vitest",
         "mocha": "mocha", "prisma": "prisma", "@prisma/client": "prisma", "typeorm": "typeorm",
         "sequelize": "sequelize", "mongoose": "mongoose", "knex": "knex", "aws-cdk-lib": "aws-cdk"}
TEXT_FW = [  # (manifestes, motif, framework) — motif cherché comme mot entier
    ({"pyproject.toml", "Pipfile", "setup.py", "requirements.txt"}, [
        ("django", "django"), ("flask", "flask"), ("fastapi", "fastapi"), ("apache-airflow", "airflow"),
        ("dbt-core", "dbt"), ("pyspark", "pyspark"), ("prefect", "prefect"), ("dagster", "dagster"),
        ("celery", "celery"), ("sqlalchemy", "sqlalchemy"), ("pandas", "pandas"), ("pytest", "pytest")]),
    ({"pom.xml", "build.gradle", "build.gradle.kts"}, [("spring-boot", "spring-boot")]),
    ({"go.mod"}, [("github.com/gin-gonic/gin", "gin"), ("github.com/labstack/echo", "echo"),
                  ("github.com/gofiber/fiber", "fiber")]),
    ({"Gemfile"}, [("rails", "rails")]),
    ({"composer.json"}, [("laravel/framework", "laravel"), ("symfony/framework-bundle", "symfony")]),
]
API_FW = {"express", "fastify", "koa", "nestjs", "hapi", "django", "flask", "fastapi", "spring-boot", "rails",
          "laravel", "symfony", "gin", "echo", "fiber"}
FRONT_FW = {"react", "vue", "angular", "svelte", "sveltekit", "next", "nuxt"}
DATA_FW = {"airflow", "dbt", "pyspark", "prefect", "dagster"}
CI_RE = {"github-actions": r"^\.github/workflows/[^/]+\.ya?ml$", "gitlab-ci": r"^\.gitlab-ci\.ya?ml$",
         "circleci": r"^\.circleci/config\.ya?ml$", "jenkins": r"(?:^|/)Jenkinsfile$",
         "azure-pipelines": r"^azure-pipelines\.ya?ml$", "bitbucket": r"^bitbucket-pipelines\.yml$",
         "travis": r"^\.travis\.yml$"}
IAC_FILES = {"Pulumi.yaml": "pulumi", "serverless.yml": "serverless", "cdk.json": "cdk", "Chart.yaml": "helm",
             "kustomization.yaml": "kustomize"}
MONOREPO_FILES = {"pnpm-workspace.yaml": "pnpm-workspaces", "nx.json": "nx", "turbo.json": "turbo",
                  "lerna.json": "lerna", "go.work": "go-workspace"}

CODE_LANGS = {"JavaScript", "TypeScript", "Python", "Java", "C#", "Go"}  # langages couverts par les fiches de greenskill
BASE_WEIGHTS = {"repo": 10, "ci": 20, "container": 10, "deps": 15, "runtime": 20, "tests": 15,
                "frontend": 15, "data": 15, "infra": 10}
TYPE_WEIGHTS = {"api": {"runtime": 25}, "frontend": {"frontend": 25, "runtime": 10},
                "library": {"deps": 25, "runtime": 10}, "cli": {"deps": 20, "runtime": 15},
                "data": {"data": 25, "runtime": 20}, "iac": {"infra": 25}}


def weights_for(types):
    """Poids par domaine : base, remplacés par le max des types du dépôt (un projet api+frontend garde runtime=25)."""
    w = dict(BASE_WEIGHTS)
    for d in {d for t in types for d in TYPE_WEIGHTS.get(t, {})}:
        w[d] = max(TYPE_WEIGHTS[t][d] for t in types if d in TYPE_WEIGHTS.get(t, {}))
    return w


def git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, errors="replace")
    return r.stdout if r.returncode == 0 else None


def find_repos(root, max_depth):
    if (root / ".git").exists():
        return [root]
    repos = []
    for dirpath, dirnames, _ in os.walk(root):
        if ".git" in dirnames or os.path.isfile(os.path.join(dirpath, ".git")):
            repos.append(Path(dirpath))
            dirnames[:] = []
            continue
        if len(Path(dirpath).relative_to(root).parts) >= max_depth:
            dirnames[:] = []
            continue
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
    return repos or [root]  # aucun .git : on audite le dossier tel quel


def list_files(repo):
    out = git(repo, "ls-files", "-z")
    if out is not None and (repo / ".git").exists():
        return [f for f in out.split("\0") if f], True
    files = []
    for dirpath, dirnames, filenames in os.walk(repo):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        rel = Path(dirpath).relative_to(repo)
        files += [(rel / f).as_posix() for f in filenames]
    return files, False


def read(path, limit=2_000_000):
    try:
        return path.read_text(errors="replace")[:limit] if path.stat().st_size <= limit else ""
    except OSError:
        return ""


def scan_repo(repo, rid):
    files, is_git = list_files(repo)
    artifacts = [f for f in files if ARTIFACT_RE.search(f)]
    src = [f for f in files if not ARTIFACT_RE.search(f)]
    by_name = defaultdict(list)
    for f in src:
        by_name[f.rsplit("/", 1)[-1]].append(f)

    langs, lines = Counter(), 0
    for f in src:
        lang = LANGS.get(os.path.splitext(f)[1])
        if lang:
            n = read(repo / f, 1_000_000).count("\n")
            langs[lang] += n
            lines += n

    ecosystems = {}
    for eco, (manifests, locks) in ECOSYSTEMS.items():
        m = sorted(f for name in manifests for f in by_name.get(name, []))
        if m:
            ecosystems[eco] = {"manifests": m, "lockfiles": sorted(f for name in locks for f in by_name.get(name, []))}

    frameworks, cli, lib = set(), False, False
    for f in by_name.get("package.json", []):
        try:
            pkg = json.loads(read(repo / f) or "{}")
        except json.JSONDecodeError:
            continue
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        frameworks |= {JS_FW[d] for d in deps if d in JS_FW}
        cli |= bool(pkg.get("bin"))
        if f == "package.json" and not pkg.get("private"):
            lib |= any(k in pkg for k in ("exports", "module", "types", "typings", "files"))
    for manifests, patterns in TEXT_FW:
        text = "\n".join(read(repo / f).lower() for name in manifests for f in by_name.get(name, []))
        frameworks |= {fw for pat, fw in patterns if re.search(r"(?<![\w-])" + re.escape(pat) + r"(?![\w-])", text)}
    pyproject = read(repo / "pyproject.toml")
    cli |= "[project.scripts]" in pyproject or "[tool.poetry.scripts]" in pyproject
    lib |= ("setup.py" in by_name or "[build-system]" in pyproject) and "python" in ecosystems

    ci = {name: sorted(f for f in src if re.search(rx, f)) for name, rx in CI_RE.items()}
    ci = {k: v for k, v in ci.items() if v}
    containers = {
        "dockerfiles": sorted(f for f in src if re.search(r"(?:^|/)(?:Dockerfile(?:\.[\w.-]+)?|[\w.-]+\.dockerfile)$", f)),
        "compose": sorted(f for f in src if re.search(r"(?:^|/)(?:docker-)?compose(?:\.[\w-]+)?\.ya?ml$", f)),
        "dockerignore": sorted(by_name.get(".dockerignore", [])),
    }
    iac = defaultdict(list)
    for f in src:
        if f.endswith(".tf"):
            iac["terraform"].append(f)
        elif f.rsplit("/", 1)[-1] in IAC_FILES:
            iac[IAC_FILES[f.rsplit("/", 1)[-1]]].append(f)
    monorepo = [tool for name, tool in MONOREPO_FILES.items() if name in src]
    try:
        if "workspaces" in json.loads(read(repo / "package.json") or "{}"):
            monorepo.append("npm-workspaces")
    except json.JSONDecodeError:
        pass
    if "[workspace]" in read(repo / "Cargo.toml"):
        monorepo.append("cargo-workspace")

    tests = [f for f in src if TEST_RE.search(f)]
    notebooks = sum(f.endswith(".ipynb") for f in src)

    types = []
    if frameworks & API_FW:
        types.append("api")
    if frameworks & FRONT_FW:
        types.append("frontend")
    if frameworks & DATA_FW or notebooks >= 3:
        types.append("data")
    if lib and not frameworks & (API_FW | FRONT_FW | DATA_FW) and not containers["dockerfiles"]:
        types.append("library")
    if cli:
        types.append("cli")
    if not types:
        types = ["iac"] if iac and not langs.keys() - {"Terraform", "Shell"} else ["unknown"]

    size_pack_mb = commits_30d = None
    lfs = set()
    if is_git:
        stats = dict(l.split(": ", 1) for l in (git(repo, "count-objects", "-v") or "").splitlines() if ": " in l)
        size_pack_mb = round((int(stats.get("size-pack", 0)) + int(stats.get("size", 0))) / 1024, 1)
        commits_30d = int((git(repo, "rev-list", "--count", "--since=30.days.ago", "HEAD") or "0").strip() or 0)
        lfs = set((git(repo, "lfs", "ls-files", "-n") or "").splitlines())
    large = []
    for f in files:
        try:
            size = (repo / f).stat().st_size
        except OSError:
            continue
        if size > LARGE_FILE and f not in lfs:
            large.append((f, size))

    profile = {
        "id": rid, "path": str(repo), "scanner_version": VERSION, "scanned_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "git": {"is_repo": is_git, "size_pack_mb": size_pack_mb, "commits_30d": commits_30d, "lfs_files": len(lfs)},
        "size": {"files": len(src), "lines": lines},
        "languages": dict(langs.most_common()),
        "ecosystems": ecosystems,
        "frameworks": sorted(frameworks),
        "ci": ci,
        "containers": containers,
        "iac": dict(iac),
        "monorepo": monorepo,
        "tests": {"files": len(tests), "js_files": sum(bool(JS_EXT.search(f)) for f in tests)},
        "notebooks": notebooks,
        "project_types": types,
    }
    if not files:  # dépôt vide : rien à noter, sorti du score
        profile.update(project_types=["empty"], specialists=[])
        return profile, []
    profile["specialists"] = route(profile)
    return profile, hygiene(repo, profile, artifacts, large)


def route(p):
    """Détection → spécialistes. Ajouter ici chaque nouveau skill spécialiste (contract.md §7)."""
    types, s = p["project_types"], []
    if p["ci"]:  # tous les outils de CI : règles communes, syntaxe par outil (green-ci/references)
        s.append("green-ci")
    if p["containers"]["dockerfiles"] or p["containers"]["compose"]:
        s.append("green-docker")
    if p["languages"].keys() & CODE_LANGS:  # le code est analysé et jugé par greenskill-analyser lui-même
        s.append("greenskill")
    if p["tests"]["js_files"] and ("api" in types or "frontend" not in types):
        s.append("green-test-node")
    if "terraform" in p["iac"]:
        s.append("green-terraform")
    if "frontend" in types:
        s.append("green-frontend")
    return s


def hygiene(repo, p, artifacts, large):
    checks = []

    def add(rule, title, note, evidence, **extra):
        c = {"rule": rule, "domain": "repo", "title": title, "note": note, "evidence": evidence}
        if note in (0, 1):
            c.update(extra)
        checks.append(c)

    is_git = p["git"]["is_repo"]

    # REPO-01 artefacts générés versionnés
    if not is_git:
        add("REPO-01", "Aucun artefact généré versionné", "NA", ["pas un dépôt git"])
    elif not artifacts:
        add("REPO-01", "Aucun artefact généré versionné", 2, ["git ls-files : 0 fichier généré suivi"])
    else:
        groups = Counter()
        for f in artifacts:
            m = ARTIFACT_RE.search(f)
            groups[f[:m.end()] if m.group(1) else "*." + m.group(2)] += 1
        add("REPO-01", "Aucun artefact généré versionné", 0,
            [f"{g} ({n} fichiers)" for g, n in groups.most_common(5)],
            finding=f"{len(artifacts)} fichiers générés suivis par git",
            fix="git rm -r --cached <dossier> puis l'ajouter au .gitignore. Si le dossier est voulu "
                "(ex. dist/ d'une GitHub Action JS), passer la note à 2 avec la justification.",
            priority="P2", effort="S",
            waste={"basis": "téléchargés à chaque clone et checkout CI ; diffs et revues alourdis"})

    # REPO-02 gros fichiers hors LFS
    total_mb = sum(s for _, s in large) / 1024 / 1024
    if not large:
        add("REPO-02", "Pas de gros fichier hors LFS", 2, ["aucun fichier suivi > 5 Mo hors LFS"])
    else:
        add("REPO-02", "Pas de gros fichier hors LFS", 1 if total_mb < 20 else 0,
            [f"{f} ({s / 1024 / 1024:.1f} Mo)" for f, s in sorted(large, key=lambda x: -x[1])[:5]],
            finding=f"{len(large)} fichier(s) > 5 Mo, {total_mb:.0f} Mo au total",
            fix="Déplacer vers Git LFS ou un stockage d'artefacts ; purger l'historique si besoin (git filter-repo).",
            priority="P2", effort="M",
            waste={"value": round(total_mb, 1), "unit": "Mo par clone/checkout",
                   "basis": "somme des fichiers suivis > 5 Mo"})

    # REPO-03 lockfiles : un par écosystème, un seul gestionnaire JS
    problems, note = [], 2
    for eco, d in p["ecosystems"].items():
        if not ECOSYSTEMS[eco][1]:
            continue
        if eco == "go" and "require" not in "".join(read(repo / m) for m in d["manifests"]):
            continue
        if not d["lockfiles"]:
            problems.append(f"{d['manifests'][0]} : aucun lockfile ({eco})")
            note = 0
    js_locks = p["ecosystems"].get("js", {}).get("lockfiles", [])
    by_dir = defaultdict(list)
    for f in js_locks:
        by_dir[f.rpartition("/")[0] or "."].append(f.rsplit("/", 1)[-1])
    for d, names in by_dir.items():
        if len(names) > 1:
            problems.append(f"{d}/ : {', '.join(sorted(names))}")
            note = 0
    managers = {ECOSYSTEMS["js"][1][f.rsplit("/", 1)[-1]] for f in js_locks}
    if len(managers) > 1 and note == 2:
        problems.append(f"gestionnaires JS mélangés : {', '.join(sorted(managers))}")
        note = 1
    lock_ecos = [e for e in p["ecosystems"] if ECOSYSTEMS[e][1]]
    if not lock_ecos:
        add("REPO-03", "Un lockfile par écosystème, un seul gestionnaire", "NA", ["aucun manifeste de dépendances"])
    elif note == 2:
        add("REPO-03", "Un lockfile par écosystème, un seul gestionnaire", 2,
            [f"{e} : {', '.join(p['ecosystems'][e]['lockfiles']) or 'sans dépendance'}" for e in lock_ecos])
    else:
        add("REPO-03", "Un lockfile par écosystème, un seul gestionnaire", note, problems,
            finding="; ".join(problems),
            fix="Committer un lockfile unique par écosystème et supprimer ceux des autres gestionnaires "
                "(installs reproductibles, clé de cache CI stable).",
            priority="P2", effort="S",
            waste={"basis": "résolution complète des dépendances à chaque install, cache CI inefficace"})

    # REPO-04 taille de l'historique
    mb = p["git"]["size_pack_mb"]
    if mb is None:
        add("REPO-04", "Historique git de taille raisonnable", "NA", ["pas un dépôt git"])
    else:
        n = 2 if mb < 100 else 1 if mb < 500 else 0
        add("REPO-04", "Historique git de taille raisonnable", n, [f"git count-objects -v : {mb:.0f} Mo"],
            finding=f"historique de {mb:.0f} Mo",
            fix="Clones superficiels en CI (fetch-depth: 1, --filter=blob:none) ; purger les gros blobs si justifié.",
            priority="P3" if n == 1 else "P2", effort="M",
            waste={"value": round(mb), "unit": "Mo par clone complet",
                   "basis": "taille du pack ; ne concerne que les clones complets (dev, CI avec fetch-depth: 0)"})
    return checks


def main():
    ap = argparse.ArgumentParser(description="greenerthestack : scan d'un ou plusieurs dépôts")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--out", help="dossier de sortie, hors des dépôts (défaut : dossier temporaire)")
    ap.add_argument("--max-depth", type=int, default=3)
    a = ap.parse_args()
    out = Path(a.out or Path(tempfile.gettempdir()) / f"greenerthestack-{time.strftime('%Y%m%d-%H%M%S')}" / "depots").resolve()

    repos = []
    for p in a.paths:
        root = Path(p).expanduser().resolve()
        if not root.is_dir():
            sys.exit(f"introuvable : {root}")
        repos += [r for r in find_repos(root, a.max_depth) if r not in repos]
    for r in repos:
        if out == r or r in out.parents:
            sys.exit(f"--out ({out}) est dans le dépôt audité {r} : choisir un dossier hors des dépôts.")

    names = Counter(r.name for r in repos)
    ids = ["__".join(r.parts[-2:]) if names[r.name] > 1 else r.name for r in repos]
    index = []
    for repo, rid in zip(repos, ids):
        profile, checks = scan_repo(repo, rid)
        d = out / rid / "findings"
        d.mkdir(parents=True, exist_ok=True)
        (out / rid / "profile.json").write_text(json.dumps(profile, indent=2, ensure_ascii=False))
        (d / "repo-hygiene.json").write_text(json.dumps(
            {"repo": rid, "skill": "scan", "version": VERSION, "checks": checks}, indent=2, ensure_ascii=False))
        index.append({"id": rid, "path": str(repo)})
        total = sum(profile["languages"].values()) or 1
        langs = " · ".join(f"{l} {n * 100 // total}%" for l, n in list(profile["languages"].items())[:3]) or "—"
        notes = " ".join(f"{c['rule'][5:]}={c['note']}" for c in checks) or "dépôt vide, ignoré"
        print(f"{rid}  [{', '.join(profile['project_types'])}]  {langs}\n"
              f"  → {', '.join(profile['specialists']) or 'aucun spécialiste'}  |  REPO {notes}")
    (out / "index.json").write_text(json.dumps(
        {"version": VERSION, "generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "repos": index}, indent=2))
    print(f"\n{len(index)} dépôt(s) · sorties : {out}")


if __name__ == "__main__":
    main()
