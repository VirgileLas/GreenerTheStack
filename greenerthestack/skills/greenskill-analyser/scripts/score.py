#!/usr/bin/env python3
"""greenerthestack · score : verdicts du juge + constats des spécialistes (contract.md) → <audit>/summary.json et
tableaux Markdown sur stdout.

Usage : python3 score.py <audit>
<audit>/depots : sorties de scan.py et des spécialistes ; <audit>/code : sorties de detect.py, avec consolide.json
et verdicts.json (écrit par le juge). Avant de noter :
  - les verdicts sur le code deviennent, par dépôt, les checks du domaine runtime (depots/<id>/findings/greenskill.json) ;
  - un constat de spécialiste jugé Justifié passe à 2 dans le fichier du spécialiste (le juge a le dernier mot).
Les poids viennent de project_types dans chaque profile.json (corriger ce champ, pas les poids).
"""
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from scan import weights_for  # noqa: E402

NOTES = (0, 1, 2)
EFFORT_COST = {"S": 1, "M": 3, "L": 8}
PRIO = {"P1": 0, "P2": 1, "P3": 2}
LEVELS = [(85, "Exemplaire"), (70, "Solide"), (50, "À consolider"), (30, "Fragile"), (0, "Critique")]


RULE_HEAD = re.compile(r"^## ((?:COM|JS|PY|JAVA|CS|GO)-\d+) · (.+?) · .*detect\.py : (?:oui|partiel)", re.M)
LANG_REF = {"JavaScript": "javascript.md", "TypeScript": "javascript.md", "Python": "python.md", "Java": "java.md",
            "C#": "csharp.md", "Go": "go.md"}
REFS = Path(__file__).resolve().parent.parent / "references"


def _inside(file, root):
    f, r = Path(file).resolve(), Path(root).resolve()
    return f == r or r in f.parents


def apply_verdicts(audit):
    """Verdicts du juge → checks runtime par dépôt, et spécialistes jugés Justifiés passés à 2. Renvoie les avertissements."""
    code, depots = audit / "code", audit / "depots"
    if not (code / "consolide.json").exists() or not (code / "verdicts.json").exists():
        return []
    constats = {k["id"]: k for k in json.loads((code / "consolide.json").read_text())["constats"]}
    verdicts, warnings = json.loads((code / "verdicts.json").read_text()), []
    repos = json.loads((depots / "index.json").read_text())["repos"]
    judged = defaultdict(list)
    for cid, v in verdicts.items():
        k = constats.get(cid)
        if not k:
            warnings.append(f"verdicts.json : {cid} absent de consolide.json")
        elif k["source"].startswith("L"):  # constat sur le code (couches 1 à 3)
            repo = next((r for r in repos if k.get("file") and _inside(k["file"], r["path"])), None)
            if repo:
                judged[repo["id"]].append((k, v))
        elif v.get("verdict") == "Justifié" and k.get("spec_file"):
            f = Path(k["spec_file"])
            data = json.loads(f.read_text())
            ch = data["checks"][k["spec_index"]]
            if ch.get("note") in (0, 1):
                ch.update(note=2, note_specialiste=ch["note"], justification=v.get("raison", "jugé justifié"))
                f.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    for r in repos:
        profile = json.loads((depots / r["id"] / "profile.json").read_text())
        if "greenskill" not in profile.get("specialists", []):
            continue
        refs = ["commun.md"] + sorted({LANG_REF[l] for l in profile["languages"] if l in LANG_REF})
        rules = {m.group(1): m.group(2) for f in refs for m in RULE_HEAD.finditer((REFS / f).read_text())}
        waste = [(k, v) for k, v in judged[r["id"]] if v.get("verdict") == "Gaspillage"]
        for k, _ in waste:  # règle trouvée en lisant (« detect.py : non ») : notée aussi
            for rule in k["rules"]:
                rules.setdefault(rule, rule)
        checks = []
        for rule, title in sorted(rules.items()):
            hits = [(k, v) for k, v in waste if rule in k["rules"]]
            if not hits:
                checks.append({"rule": rule, "domain": "runtime", "title": title, "note": 2,
                               "evidence": ["detect.py et juge : aucun gaspillage confirmé"]})
                continue
            severe = any(k.get("nxm") or k.get("impact") == "élevé" or k["source"] != "L1" for k, _ in hits)
            checks.append({
                "rule": rule, "domain": "runtime", "title": title, "note": 0 if severe else 1,
                "evidence": [f"{os.path.relpath(Path(k['file']).resolve(), Path(r['path']).resolve())}:{k['line']}" for k, _ in hits],
                "finding": f"{len(hits)} gaspillage(s) confirmé(s) : " + " ; ".join(v.get("raison", k["id"]) for k, v in hits[:3]),
                "fix": " ; ".join(v["correction"] for _, v in hits if v.get("correction"))[:500] or "voir le rapport",
                "priority": "P1" if severe else "P2",
                "effort": "S" if all(v.get("niveau") == "local" for _, v in hits) else "M",
                **({"waste": {"basis": " ; ".join(v["gain"] for _, v in hits if v.get("gain"))}}
                   if any(v.get("gain") for _, v in hits) else {})})
        (depots / r["id"] / "findings" / "greenskill.json").write_text(json.dumps(
            {"repo": r["id"], "skill": "greenskill", "version": "1.0.0", "checks": checks}, indent=2, ensure_ascii=False))
    return warnings


def level(s):
    return next(name for t, name in LEVELS if s >= t)


def load_checks(repo_dir, rid):
    checks, skills, warnings = [], set(), []
    for f in sorted((repo_dir / "findings").glob("*.json")):
        try:
            data = json.loads(f.read_text())
        except (json.JSONDecodeError, OSError) as e:
            warnings.append(f"{rid}/{f.name} : JSON invalide ({e})")
            continue
        skill = data.get("skill") or f.stem
        skills.add(skill)
        for i, c in enumerate(data.get("checks", [])):
            if not isinstance(c, dict) or not c.get("rule") or not c.get("domain") or c.get("note") not in (*NOTES, "NA", "NV"):
                warnings.append(f"{rid}/{f.name} #{i} : check invalide (rule, domain, note requis) → ignoré")
                continue
            c = {**c, "skill": skill, "repo": rid}
            if c["note"] in NOTES and not c.get("evidence"):
                warnings.append(f"{rid} {c['rule']} : note {c['note']} sans preuve → NV")
                c["note"] = "NV"
            checks.append(c)
    return checks, skills, warnings


def score_repo(checks, weights):
    by = defaultdict(list)
    for c in checks:
        if c["note"] in NOTES:
            by[c["domain"]].append(c["note"])
    domains = {d: {"score": 100 * sum(n) / (2 * len(n)), "n": len(n), "weight": weights.get(d, 10)}
               for d, n in by.items()}
    total = sum(v["weight"] for v in domains.values())
    score = sum(v["score"] * v["weight"] for v in domains.values()) / total if total else None
    for c in checks:
        if c["note"] in (0, 1):
            d = domains[c["domain"]]
            c["gain"] = (2 - c["note"]) / (2 * d["n"]) * d["weight"] / total * 100 if total else 0
    return score, domains


def rank_key(c):
    return PRIO.get(c.get("priority"), 2), -c["gain"] / EFFORT_COST.get(c.get("effort"), 3)


def waste_str(c):
    w = c.get("waste") or {}
    return f"{w['value']} {w.get('unit', '')}".strip() if w.get("value") is not None else w.get("basis", "")


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    audit = Path(sys.argv[1]).resolve()
    out = audit / "depots"
    index = json.loads((out / "index.json").read_text())
    repos, failing, warnings = [], [], apply_verdicts(audit)
    for entry in index["repos"]:
        rid = entry["id"]
        profile = json.loads((out / rid / "profile.json").read_text())
        checks, skills, w = load_checks(out / rid, rid)
        warnings += w
        score, domains = score_repo(checks, weights_for(profile["project_types"]))
        failing += [c for c in checks if c["note"] in (0, 1)]
        repos.append({
            "id": rid, "types": profile["project_types"],
            "score": None if score is None else round(score, 1),
            "domains": {d: round(v["score"], 1) for d, v in sorted(domains.items())},
            "specialists": profile["specialists"],
            "not_covered": [s for s in profile["specialists"] if s not in skills],
            "nv": [f"{c['rule']} {c['title']}" for c in checks if c["note"] == "NV"],
        })

    scored = [r["score"] for r in repos if r["score"] is not None]
    planned = sum(len(r["specialists"]) for r in repos)
    ran = planned - sum(len(r["not_covered"]) for r in repos)
    global_score = round(sum(scored) / len(scored), 1) if scored else None
    failing.sort(key=rank_key)
    for c in failing:
        c["gain"] = round(c["gain"], 1)

    by_rule = defaultdict(list)
    for c in failing:
        by_rule[c["rule"]].append(c)
    systemic = sorted(
        ({"rule": r, "title": cs[0]["title"], "repos": [c["repo"] for c in cs],
          "global_gain": round(sum(c["gain"] for c in cs) / len(repos), 1)}
         for r, cs in by_rule.items() if len({c["repo"] for c in cs}) >= 2),
        key=lambda s: -s["global_gain"])

    doms = sorted({d for r in repos for d in r["domains"]})
    summary = {"global_score": global_score, "coverage": [ran, planned], "domains_scored": doms, "level": None if global_score is None else level(global_score),
               "repos": repos, "actions": failing, "systemic": systemic, "warnings": warnings}
    (audit / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))

    # --- Markdown ---
    if global_score is None:
        print("## Score global : non calculable (aucun check noté)")
    else:
        print(f"## Score global : {global_score:.0f}/100 — {level(global_score)} ({len(scored)} dépôt(s) notés)")
        print(f"Domaines notés : {', '.join(doms)} (deux scores ne se comparent que sur les mêmes domaines)")
        print(f"Couverture : {ran}/{planned} spécialistes exécutés"
              + (" — **score partiel**, les domaines non audités sont absents du calcul\n" if ran < planned else "\n"))
    print("| Dépôt | Type | Score | " + " | ".join(doms) + " |")
    print("|---|---|---|" + "---|" * len(doms))
    for r in repos:
        s = "—" if r["score"] is None else f"{r['score']:.0f}"
        print(f"| {r['id']} | {', '.join(r['types'])} | {s} | "
              + " | ".join(f"{r['domains'][d]:.0f}" if d in r["domains"] else "—" for d in doms) + " |")
    print("\n## Actions classées\n\n| # | Prio | Effort | Gain | Règle | Dépôt | Constat | Gaspillage |\n|---|---|---|---|---|---|---|---|")
    for i, c in enumerate(failing, 1):
        print(f"| {i} | {c.get('priority', '?')} | {c.get('effort', '?')} | +{c['gain']} | {c['rule']} | "
              f"{c['repo']} | {c.get('finding', c['title'])} | {waste_str(c)} |")
    if systemic:
        print("\n## Patterns systémiques\n")
        for s in systemic:
            print(f"- {s['rule']} {s['title']} : {', '.join(s['repos'])} (+{s['global_gain']} pts global)")
    if any(r["not_covered"] for r in repos):
        print("\n## Non couvert (spécialiste non exécuté)\n")
        for r in repos:
            if r["not_covered"]:
                print(f"- {r['id']} : {', '.join(r['not_covered'])}")
    if any(r["nv"] for r in repos):
        print("\n## Non vérifiable\n")
        for r in repos:
            for n in r["nv"]:
                print(f"- {r['id']} : {n}")
    if warnings:
        print("\n## Avertissements\n")
        print("\n".join(f"- {w}" for w in warnings))
    print(f"\n(summary.json : {audit / 'summary.json'})")


if __name__ == "__main__":
    main()
