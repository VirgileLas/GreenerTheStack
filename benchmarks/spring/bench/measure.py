"""Chauffe la JVM (30 s, non mesurée), lance k6 puis lit Prometheus et le cgroup sur la fenêtre du run.
Usage : python3 measure.py <label> [rate]"""
import json, subprocess, sys, time, urllib.parse, urllib.request
label, rate, here = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else '4'), sys.path[0]
def k6(dur, out=None):
    cmd = ['docker', 'run', '--rm', '--network', 'bench-spring_default', '-v', f'{here}:/s', '-e', f'RATE={rate}',
           '-e', f'DUR={dur}', 'grafana/k6:0.54.0', 'run', '--quiet'] + (['--summary-export', f'/s/{out}'] if out else []) + ['/s/load.js']
    return subprocess.run(cmd, capture_output=True, text=True)
def cg(f):  # cgroup v2 du conteneur app : CPU (µs) ou mémoire (octets) ; SQLite tourne dans la JVM, donc compris
    out = subprocess.run(['docker', 'exec', 'bench-spring-app-1', 'cat', f'/sys/fs/cgroup/{f}'], capture_output=True, text=True).stdout
    return int(out.split()[1]) / 1e6 if f == 'cpu.stat' else int(out)
k6('30s')
time.sleep(10)
c0, t0 = cg('cpu.stat'), time.time()
r = k6('60s', f'k6-{label}.json')
c1 = cg('cpu.stat')
mem = cg('memory.current')
time.sleep(12)
w = f'{int(time.time() - t0)}s'
def q(expr):
    return json.load(urllib.request.urlopen('http://localhost:9091/api/v1/query?' + urllib.parse.urlencode({'query': expr})))['data']['result']
def by(expr):
    return {x['metric'].get('uri', ''): float(x['value'][1]) for x in q(expr)}
reqs = by(f'sum by (uri)(increase(http_server_requests_seconds_count{{uri!~"/actuator.*"}}[{w}]))')
sql = by(f'sum by (uri)(increase(sql_queries_total[{w}]))')
p95 = by(f'histogram_quantile(0.95, sum by (le, uri)(increase(http_server_requests_seconds_bucket{{uri!~"/actuator.*"}}[{w}])))')
total = sum(reqs.values())
m = json.load(open(f'{here}/k6-{label}.json')).get('metrics', {})
res = {'label': label, 'rate': rate, 'requetes_http': round(total), 'cpu_s': round(c1 - c0, 2),
       'cpu_ms_par_req': round(1000 * (c1 - c0) / total, 2) if total else None, 'mem_conteneur_mo': round(mem / 2**20, 1),
       'k6_p95_ms': round(m.get('http_req_duration', {}).get('p(95)', 0), 1), 'k6_echecs': m.get('http_req_failed', {}).get('value'),
       'k6_iterations_ratees': m.get('dropped_iterations', {}).get('count', 0),
       'par_route': {u: {'req': round(reqs[u]), 'sql_par_req': round(sql.get(u, 0) / reqs[u], 1),
                         'p95_ms': round(1000 * p95[u], 1) if p95.get(u) == p95.get(u) else None}
                     for u in sorted(reqs) if reqs[u] >= 1}}
json.dump(res, open(f'{here}/result-{label}.json', 'w'), indent=1, ensure_ascii=False)
print(json.dumps(res, indent=1, ensure_ascii=False))
if r.returncode: print(r.stderr[-1500:])
