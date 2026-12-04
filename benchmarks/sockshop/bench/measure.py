"""Niveau 3 : charge. Seed des paniers, chauffe 30 s, puis k6 DUR s à RATE pages vues/s ; CPU de chaque conteneur
(cgroup) et opérations en base sur la fenêtre. Usage : python3 measure.py <label> <before|after> [rate] → result-<label>.json"""
import json, os, subprocess, sys, time
from common import SERVICES, cpu_s, mongo_ops, mysql_queries, mysql_noise, seed_carts
label, tag, rate = sys.argv[1], sys.argv[2], (sys.argv[3] if len(sys.argv) > 3 else '2')
here = os.path.dirname(os.path.abspath(__file__))
def k6(dur, out=None):
    cmd = ['docker', 'run', '--rm', '--network', 'bench-sockshop_default', '-v', f'{here}:/s', '-e', f'RATE={rate}', '-e', f'DUR={dur}',
           '-e', f"NAVBAR={'apres' if tag == 'after' else 'avant'}", 'grafana/k6:0.54.0', 'run', '--quiet']
    return subprocess.run(cmd + (['--summary-export', f'/s/{out}'] if out else []) + ['/s/load.js'], capture_output=True, text=True)
seed_carts(tag)
k6('30s'); time.sleep(10)
nz = mysql_noise()
c0, q0, o0, t0 = {s: cpu_s(s) for s in SERVICES}, mysql_queries(), mongo_ops(), time.time()
r = k6(os.environ.get('DUR', '60s'), f'k6-{label}.json')
c1, q1, o1, t1 = {s: cpu_s(s) for s in SERVICES}, mysql_queries(), mongo_ops(), time.time()
# CPU au repos (JVM, bases) : 30 s sans charge juste après le run, retiré au prorata de la durée du run.
# Sans ça, le socle est réparti sur peu de pages à faible débit et le CPU par page dépend du débit choisi.
time.sleep(5); i0, ti = {s: cpu_s(s) for s in SERVICES}, time.time(); time.sleep(30)
idle = {s: (cpu_s(s) - i0[s]) / (time.time() - ti) for s in SERVICES}
m = json.load(open(f'{here}/k6-{label}.json'))['metrics']
pages = m['iterations']['count']
names = ['GET /cart', 'GET /catalogue/{id}', 'GET /catalogue', 'GET /catalogue/size', 'GET /tags', 'POST /cart']
cpu = {s: round(1000 * max(0, c1[s] - c0[s] - idle[s] * (t1 - t0)) / pages, 2) for s in SERVICES}
brut = round(1000 * sum(c1[s] - c0[s] for s in SERVICES) / pages, 2)
res = {'label': label, 'rate': rate, 'pages_vues': pages, 'appels_api': m['http_reqs']['count'],
       'appels_api_par_page': round(m['http_reqs']['count'] / pages, 2),
       'cpu_ms_par_page': round(sum(cpu.values()), 2), 'cpu_brut_ms_par_page': brut,
       'cpu_repos_ms_par_s': {s: round(1000 * v, 1) for s, v in idle.items()}, **{f'cpu_{s.replace("-", "_")}_ms': v for s, v in cpu.items()},
       'mysql_par_page': round((q1 - q0 - nz) / pages, 2), 'mongo_par_page': round((o1 - o0) / pages, 2),
       'k6_p95_ms': round(m['http_req_duration']['p(95)'], 1), 'k6_echecs': m['http_req_failed']['value'],
       'k6_iterations_ratees': m.get('dropped_iterations', {}).get('count', 0),
       'par_route': {n: {'req': m.get(f'http_reqs{{name:{n}}}', {}).get('count', 0),
                         'p95_ms': round(m[f'http_req_duration{{name:{n}}}']['p(95)'], 1)}
                     for n in names if m.get(f'http_reqs{{name:{n}}}', {}).get('count')}}
json.dump(res, open(f'{here}/result-{label}.json', 'w'), indent=1, ensure_ascii=False)
print(json.dumps({k: v for k, v in res.items() if k != 'par_route'}, ensure_ascii=False))
if res['k6_iterations_ratees']: print(f"ATTENTION : {res['k6_iterations_ratees']} pages perdues, saturé à {rate}/s", file=sys.stderr)
if r.returncode and r.returncode != 99: print(r.stderr[-1500:], file=sys.stderr)
