"""Lance k6 puis lit Prometheus sur la fenêtre du run. Usage : python3 measure.py <label>"""
import json, subprocess, sys, time, urllib.parse, urllib.request
label = sys.argv[1]
def cg(c):  # CPU cumulé du conteneur (µs), lu dans son cgroup v2 : cAdvisor ne voit pas les conteneurs sous Docker Desktop
    out = subprocess.run(['docker', 'exec', f'bench-flask-{c}-1', 'cat', '/sys/fs/cgroup/cpu.stat'], capture_output=True, text=True).stdout
    return int(out.split()[1]) / 1e6
c0 = {c: cg(c) for c in ('app', 'db')}
t0 = time.time()
k6 = subprocess.run(['docker', 'run', '--rm', '--network', 'bench-flask_default', '-v', f'{sys.path[0]}:/s',
                     '-e', f'RATE={sys.argv[2] if len(sys.argv) > 2 else 4}', 'grafana/k6:0.54.0', 'run', '--quiet', '--summary-export', f'/s/k6-{label}.json', '/s/load.js'],
                    capture_output=True, text=True)
c1 = {c: cg(c) for c in ('app', 'db')}
time.sleep(12)  # deux scrapes après la fin
w = f'{int(time.time() - t0)}s'
def q(expr):
    u = 'http://localhost:9090/api/v1/query?' + urllib.parse.urlencode({'query': expr})
    return json.load(urllib.request.urlopen(u))['data']['result']
def by(expr, key='endpoint'):
    return {r['metric'].get(key, ''): float(r['value'][1]) for r in q(expr)}
reqs = by(f'sum by (endpoint)(increase(http_request_duration_seconds_count[{w}]))')
sql = by(f'sum by (endpoint)(increase(sql_queries_total[{w}]))')
p95 = by(f'histogram_quantile(0.95, sum by (le, endpoint)(increase(http_request_duration_seconds_bucket[{w}])))')
rss = by(f'max_over_time(process_resident_memory_bytes{{job="app"}}[{w}])', 'job')
total = sum(reqs.values())
s = json.load(open(f'{sys.path[0]}/k6-{label}.json'))
m = s.get('metrics', {})
res = {'label': label, 'requetes_http': round(total),
       'cpu_app_s': round(c1['app'] - c0['app'], 2), 'cpu_db_s': round(c1['db'] - c0['db'], 2),
       'cpu_app_ms_par_req': round(1000 * (c1['app'] - c0['app']) / total, 2) if total else None,
       'cpu_db_ms_par_req': round(1000 * (c1['db'] - c0['db']) / total, 2) if total else None,
       'rss_app_mo': round(rss.get('app', 0) / 2**20, 1),
       'k6_p95_ms': round(m.get('http_req_duration', {}).get('p(95)', 0), 1),
       'k6_echecs': m.get('http_req_failed', {}).get('value'),
       'k6_iterations_ratees': m.get('dropped_iterations', {}).get('count', 0),
       'par_route': {e: {'req': round(reqs[e]), 'sql_par_req': round(sql.get(e, 0) / reqs[e], 1) if reqs[e] else None,
                         'p95_ms': round(1000 * p95[e], 1) if p95.get(e) == p95.get(e) else None}
                     for e in sorted(reqs) if reqs[e] >= 1}}
json.dump(res, open(f'{sys.path[0]}/result-{label}.json', 'w'), indent=1, ensure_ascii=False)
print(json.dumps(res, indent=1, ensure_ascii=False))
if k6.returncode: print(k6.stderr[-2000:])
