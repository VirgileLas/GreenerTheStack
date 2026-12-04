"""Copie les résultats dans benchmarks/sockshop/results, en ajoutant à chaque route ses opérations en base par appel
(MySQL + Mongo, counts-<before|after>.json) dans le champ sql_par_req que lit build.py."""
import json, shutil, sys
from pathlib import Path
dst = Path(sys.argv[1]); dst.mkdir(parents=True, exist_ok=True)
ROUTE = {'POST /cart': 'POST /cart (nouvel article)', 'GET /cart': 'GET /cart', 'GET /catalogue': 'GET /catalogue (accueil)',
         'GET /catalogue/size': 'GET /catalogue/size', 'GET /catalogue/{id}': 'GET /catalogue/{id}', 'GET /tags': 'GET /tags'}
for label in ('before', 'after', 'before-32rps', 'after-32rps'):
    counts = json.load(open(f"counts-{label.split('-')[0]}.json"))
    r = json.load(open(f'result-{label}.json'))
    for route, v in r['par_route'].items():
        c = counts[ROUTE[route]]
        v['sql_par_req'] = c['mysql_par_appel'] + c['mongo_par_appel']
    (dst / f'result-{label}.json').write_text(json.dumps(r, indent=1, ensure_ascii=False))
    shutil.copy(f'k6-{label}.json', dst)
for v in ('before', 'after'):
    shutil.copy(f'counts-{v}.json', dst)
print('ok', sorted(p.name for p in dst.iterdir()))
