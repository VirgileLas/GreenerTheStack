#!/usr/bin/env python3
"""Self-check de gh_stats.summarize sur des runs factices. Usage : python3 test_gh_stats.py"""
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from gh_stats import summarize  # noqa: E402

now = datetime(2026, 12, 1, tzinfo=timezone.utc)


def run(i, created, start, end, concl="success", branch="feat", event="push", attempt=1, wf="CI"):
    d = "2026-11-20T"
    return {"databaseId": i, "workflowName": wf, "event": event, "conclusion": concl, "headBranch": branch,
            "createdAt": d + created + "Z", "startedAt": d + start + "Z", "updatedAt": d + end + "Z", "attempt": attempt}


runs = [  # plus récent d'abord, comme gh
    run(4, "10:30:00", "10:30:00", "10:40:00", branch="main", event="schedule", wf="Nightly"),
    run(3, "10:05:00", "10:05:00", "10:15:00", attempt=2),
    run(2, "10:02:00", "10:02:00", "10:04:00", concl="cancelled"),  # superposé mais annulé : ne compte pas
    run(1, "10:00:00", "10:00:00", "10:12:00", concl="failure"),    # le run 2 démarre avant sa fin → superposé
    {**run(0, "10:00:00", "10:00:00", "10:01:00"), "createdAt": "2026-09-01T10:00:00Z"},  # hors fenêtre
]
jobs = {3: [{"name": "test", "min": 6.0, "steps": []}, {"name": "lint", "min": 2.5, "steps": []}],
        4: [{"name": "e2e", "min": 9.0, "steps": []}]}
s = summarize(runs, 30, now, lambda rid: jobs[rid])

assert s["runs"] == 4 and not s["truncated"], s
ci = next(w for w in s["workflows"] if w["workflow"] == "CI")
assert ci["runs"] == 3 and ci["median_wall_min"] == 10.0, ci  # 12, 2, 10 → 10
assert ci["failure_rate"] == 0.33 and ci["cancelled"] == 1 and ci["reruns"] == 1, ci
assert ci["superseded_not_cancelled"] == 1, ci
assert ci["sample_run"] == 3 and ci["job_min_per_run"] == 8.5 and ci["job_min_period"] == 26, ci  # 8.5 × 3
assert s["workflows"][0]["workflow"] == "CI" and s["job_min_period"] == 26 + 9, s  # trié par min-jobs

out = subprocess.run([sys.executable, Path(__file__).parent / "gh_stats.py", "."], capture_output=True, text=True,
                     env={"PATH": "/nonexistent"})
assert out.returncode == 0 and "indisponible" in out.stdout, out  # sans gh : dégradé propre
print("ok")
