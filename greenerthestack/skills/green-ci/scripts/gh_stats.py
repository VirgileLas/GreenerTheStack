#!/usr/bin/env python3
"""green-ci · gh_stats (GitHub Actions) : historique CI via gh (lecture seule) → chiffres pour quantifier le gaspillage.

Usage : python3 gh_stats.py <repo> [--days 30] [--out stats.json]
Sans gh, sans authentification ou sans remote GitHub : {"available": false, "reason": ...} et code 0.

Par workflow : nombre de runs, événements, durée murale médiane, taux d'échec, relances, runs superposés non annulés,
et minutes-jobs mesurées sur le dernier run réussi (étapes les plus longues comprises).
"""
import argparse
import json
import statistics
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

FIELDS = ["databaseId", "workflowName", "event", "conclusion", "createdAt", "startedAt", "updatedAt",
          "headBranch", "attempt"]
LIMIT = 1000


def gh(repo, *args):
    try:
        r = subprocess.run(["gh", *args], cwd=repo, capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        return None, "gh non installé"
    except subprocess.TimeoutExpired:
        return None, "gh : délai dépassé"
    if r.returncode:
        return None, r.stderr.strip()[:300]
    return json.loads(r.stdout or "null"), None


def ts(s):
    # gh renvoie 0001-01-01 pour un job ou une étape jamais démarré
    return None if not s or s.startswith("0001") else datetime.fromisoformat(s.replace("Z", "+00:00"))


def minutes(a, b):
    a, b = ts(a), ts(b)
    return max((b - a).total_seconds() / 60, 0) if a and b else 0


def fetch_jobs(repo, run_id):
    data, _ = gh(repo, "run", "view", str(run_id), "--json", "jobs")
    jobs = []
    for j in (data or {}).get("jobs", []):
        steps = [{"name": s["name"], "s": round(minutes(s.get("startedAt"), s.get("completedAt")) * 60)}
                 for s in j.get("steps", [])]
        jobs.append({"name": j["name"], "min": round(minutes(j.get("startedAt"), j.get("completedAt")), 1),
                     "steps": sorted(steps, key=lambda s: -s["s"])[:5]})
    return jobs


def summarize(runs, days, now, jobs_for):
    """runs : sortie de `gh run list` (plus récent d'abord). jobs_for(run_id) → jobs du run échantillon."""
    since = now - timedelta(days=days)
    truncated = len(runs) >= LIMIT and ts(runs[-1]["createdAt"]) >= since
    runs = [r for r in runs if ts(r["createdAt"]) >= since]
    by_wf = defaultdict(list)
    for r in runs:
        by_wf[r["workflowName"]].append(r)

    workflows = []
    for name, rs in by_wf.items():
        done = [r for r in rs if r.get("conclusion")]
        wall = [minutes(r["startedAt"], r["updatedAt"]) for r in done if ts(r.get("startedAt"))]
        # superposé : un run plus récent démarre sur la même branche avant la fin de celui-ci, qui va quand même au bout
        superseded = 0
        by_branch = defaultdict(list)
        for r in rs:
            by_branch[r.get("headBranch")].append(r)
        for brs in by_branch.values():
            brs = sorted(brs, key=lambda r: r["createdAt"])
            for cur, nxt in zip(brs, brs[1:]):
                end = ts(cur.get("updatedAt"))
                if end and ts(nxt["createdAt"]) < end and cur.get("conclusion") not in ("cancelled", None):
                    superseded += 1
        sample = next((r for r in rs if r.get("conclusion") == "success"), None)
        jobs = jobs_for(sample["databaseId"]) if sample else []
        job_min = sum(j["min"] for j in jobs)
        workflows.append({
            "workflow": name,
            "runs": len(rs),
            "events": dict(Counter(r["event"] for r in rs)),
            "median_wall_min": round(statistics.median(wall), 1) if wall else None,
            "failure_rate": round(sum(r["conclusion"] in ("failure", "timed_out") for r in done) / len(done), 2) if done else None,
            "cancelled": sum(r.get("conclusion") == "cancelled" for r in done),
            "reruns": sum((r.get("attempt") or 1) > 1 for r in rs),
            "superseded_not_cancelled": superseded,
            "sample_run": sample and sample["databaseId"],
            "job_min_per_run": round(job_min, 1) if jobs else None,
            # ponytail: run échantillon × nombre de runs ; surestime si beaucoup de runs échouent tôt
            "job_min_period": round(job_min * len(rs)) if jobs else None,
            "jobs": jobs,
        })
    workflows.sort(key=lambda w: -(w["job_min_period"] or 0))
    return {"available": True, "days": days, "truncated": truncated, "runs": len(runs),
            "job_min_period": sum(w["job_min_period"] or 0 for w in workflows), "workflows": workflows,
            "note": "minutes-jobs = durée murale des jobs du dernier run réussi × nombre de runs (≈ minutes facturées)"}


def main():
    ap = argparse.ArgumentParser(description="historique GitHub Actions via gh (lecture seule)")
    ap.add_argument("repo")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--out")
    a = ap.parse_args()

    runs, err = gh(a.repo, "run", "list", "-L", str(LIMIT), "--json", ",".join(FIELDS))
    if runs is None and err and "attempt" in err:  # anciennes versions de gh sans ce champ
        runs, err = gh(a.repo, "run", "list", "-L", str(LIMIT), "--json", ",".join(FIELDS[:-1]))
    if runs is None:
        result = {"available": False, "reason": err}
    else:
        result = summarize(runs, a.days, datetime.now(timezone.utc), lambda rid: fetch_jobs(a.repo, rid))

    text = json.dumps(result, indent=2, ensure_ascii=False)
    if a.out:
        open(a.out, "w").write(text)
    if not result["available"]:
        print(f"indisponible : {result['reason']}")
        return
    print(f"{result['runs']} runs sur {a.days} j{' (tronqué)' if result['truncated'] else ''} · "
          f"≈ {result['job_min_period']} min-jobs\n")
    print("| Workflow | Runs | Événements | Médiane (min) | Échecs | Relances | Superposés | Min-jobs/run | Min-jobs total |")
    print("|---|---|---|---|---|---|---|---|---|")
    for w in result["workflows"]:
        ev = ", ".join(f"{k} {v}" for k, v in w["events"].items())
        print(f"| {w['workflow']} | {w['runs']} | {ev} | {w['median_wall_min']} | {w['failure_rate']} | "
              f"{w['reruns']} | {w['superseded_not_cancelled']} | {w['job_min_per_run']} | {w['job_min_period']} |")
    if not a.out:
        print("\n" + text)


if __name__ == "__main__":
    main()
