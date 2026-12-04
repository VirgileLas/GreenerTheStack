#!/usr/bin/env python3
"""greenskill · mesure sous charge : un run k6, puis CPU (cgroup) et métriques par route (Prometheus).

  python3 mesure_charge.py <label> --projet <projet compose> --k6 <dossier de load.js> [--rate 4] [--conteneurs app,db]
                           [--chauffe 30s] [--prom http://localhost:9090] [--out <dossier>]

Lit, sur la fenêtre du run : le CPU de chaque conteneur dans son cgroup v2 (/sys/fs/cgroup/cpu.stat : cAdvisor ne
voit pas les conteneurs sous Docker Desktop), la mémoire (memory.current), et dans Prometheus les métriques aux noms
de Micrometer (http_server_requests_seconds{uri}, sql_queries_total{uri}) : Spring + BenchMetrics.java, ou Flask +
flask_metrics.py (assets/bench/). Écrit <out>/result-<label>.json et l'affiche. Méthode : references/mesure.md.
--chauffe : un run k6 non mesuré avant (JVM, caches) ; « 0 » pour aucun.
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path


def cgroup(container, f):
    out = subprocess.run(["docker", "exec", container, "cat", f"/sys/fs/cgroup/{f}"], capture_output=True, text=True).stdout
    return int(out.split()[1]) / 1e6 if f == "cpu.stat" else int(out or 0)  # cpu.stat : usage_usec en 1re ligne


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("label")
    ap.add_argument("--projet", required=True, help="nom du projet docker compose (préfixe des conteneurs et du réseau)")
    ap.add_argument("--k6", required=True, help="dossier qui contient load.js")
    ap.add_argument("--rate", default="4")
    ap.add_argument("--duree", default="60s")
    ap.add_argument("--conteneurs", default="app")
    ap.add_argument("--chauffe", default="30s")
    ap.add_argument("--prom", default="http://localhost:9090")
    ap.add_argument("--out", default=".")
    a = ap.parse_args(argv)
    k6dir, out = Path(a.k6).resolve(), Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    names = {c: f"{a.projet}-{c}-1" for c in a.conteneurs.split(",")}

    def k6(dur, summary=None):
        cmd = ["docker", "run", "--rm", "--network", f"{a.projet}_default", "-v", f"{k6dir}:/s", "-v", f"{out}:/o",
               "-e", f"RATE={a.rate}", "-e", f"DUR={dur}", "grafana/k6:0.54.0", "run", "--quiet"]
        return subprocess.run(cmd + (["--summary-export", f"/o/{summary}"] if summary else []) + ["/s/load.js"],
                              capture_output=True, text=True)

    if a.chauffe != "0":
        k6(a.chauffe)
        time.sleep(10)
    c0, t0 = {c: cgroup(n, "cpu.stat") for c, n in names.items()}, time.time()
    run = k6(a.duree, f"k6-{a.label}.json")
    c1 = {c: cgroup(n, "cpu.stat") for c, n in names.items()}
    mem = {c: cgroup(n, "memory.current") for c, n in names.items()}
    time.sleep(12)  # deux collectes Prometheus après la fin
    w = f"{int(time.time() - t0)}s"

    def by(expr):
        u = f"{a.prom}/api/v1/query?" + urllib.parse.urlencode({"query": expr})
        return {x["metric"].get("uri", ""): float(x["value"][1]) for x in json.load(urllib.request.urlopen(u))["data"]["result"]}
    flt = '{uri!~"/actuator.*|/metrics"}'
    reqs = by(f"sum by (uri)(increase(http_server_requests_seconds_count{flt}[{w}]))")
    sql = by(f"sum by (uri)(increase(sql_queries_total[{w}]))")
    p95 = by(f"histogram_quantile(0.95, sum by (le, uri)(increase(http_server_requests_seconds_bucket{flt}[{w}])))")
    total = sum(reqs.values())
    m = json.loads((out / f"k6-{a.label}.json").read_text()).get("metrics", {}) if (out / f"k6-{a.label}.json").exists() else {}
    res = {"label": a.label, "rate": a.rate, "requetes_http": round(total),
           "cpu_s": {c: round(c1[c] - c0[c], 2) for c in names},
           "cpu_ms_par_req": {c: round(1000 * (c1[c] - c0[c]) / total, 2) if total else None for c in names},
           "mem_conteneur_mo": {c: round(v / 2**20, 1) for c, v in mem.items()},
           "k6_p95_ms": round(m.get("http_req_duration", {}).get("p(95)", 0), 1),
           "k6_echecs": m.get("http_req_failed", {}).get("value"),
           "k6_iterations_ratees": m.get("dropped_iterations", {}).get("count", 0),
           "par_route": {u: {"req": round(reqs[u]), "sql_par_req": round(sql.get(u, 0) / reqs[u], 1),
                             "p95_ms": round(1000 * p95[u], 1) if p95.get(u) == p95.get(u) else None}  # NaN : pas de données
                         for u in sorted(reqs) if reqs[u] >= 1}}
    (out / f"result-{a.label}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print(json.dumps(res, indent=1, ensure_ascii=False))
    if res["k6_iterations_ratees"]:
        print(f"ATTENTION : {res['k6_iterations_ratees']} itérations perdues : saturé à {a.rate} req/s, "
              "CPU par requête non comparable (references/mesure.md).", file=sys.stderr)
    if run.returncode:
        print(run.stderr[-1500:], file=sys.stderr)
    return run.returncode


if __name__ == "__main__":
    sys.exit(main())
