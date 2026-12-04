"""Niveau 2 : opérations en base par appel, route par route, en appelant le front-end comme le navigateur.
Usage : python3 count.py <before|after>  → counts-<label>.json. Panier du seed c7 : 8 articles."""
import json, sys, urllib.request
from common import mysql_rows, mysql_queries, mysql_noise, mongo_ops, seed_carts
label = sys.argv[1]
seed_carts(label)
F = 'http://localhost:8079'
def call(method, path, body=None):
    r = urllib.request.Request(F + path, method=method, data=json.dumps(body).encode() if body else None,
                               headers={'Content-Type': 'application/json'})
    urllib.request.urlopen(r).read()
ROUTES = {  # nom : (méthode, chemin, corps) ; les écritures visent des paniers à part, recréés à chaque appel
    'GET /catalogue (accueil)': ('GET', '/catalogue?size=5', None),
    'GET /catalogue (catégorie)': ('GET', '/catalogue?page=40&size=6', None),
    'GET /catalogue?tags': ('GET', '/catalogue?page=2&size=6&tags=blue', None),
    'GET /catalogue/size': ('GET', '/catalogue/size', None),
    'GET /catalogue/{id}': ('GET', '/catalogue/sock-0042', None),
    'GET /tags': ('GET', '/tags', None),
    'GET /cart': ('GET', '/cart?custId=c7', None),
}
res, n = {}, 10
NZ = mysql_noise()  # aller-retours ajoutés par une lecture du compteur
for name, (m, p, b) in ROUTES.items():
    call(m, p, b)  # premier appel hors compte (création éventuelle, caches)
    r0, q0, o0 = mysql_rows(), mysql_queries(), mongo_ops()
    for _ in range(n): call(m, p, b)
    res[name] = {'mysql_par_appel': round((mysql_queries() - q0 - NZ) / n, 1), 'lignes_lues_par_appel': round((mysql_rows() - r0) / n),
                 'mongo_par_appel': round((mongo_ops() - o0) / n, 1)}
# Ajout d'un article nouveau dans un panier de 8 (c11…c20), puis du même article (incrément) : comptés un par un
for name, same in (('POST /cart (nouvel article)', False), ('POST /cart (article déjà présent)', True)):
    q, o = 0, 0
    for i in range(11, 21):
        if same: call('POST', f'/cart?custId=c{i}', {'id': 'sock-1999'})
        q0, o0 = mysql_queries(), mongo_ops()
        call('POST', f'/cart?custId=c{i}', {'id': 'sock-1999' if same else 'sock-1998'})
        q, o = q + mysql_queries() - q0 - NZ, o + mongo_ops() - o0
    res[name] = {'mysql_par_appel': round(q / 10, 1), 'mongo_par_appel': round(o / 10, 1)}
# Une page vue complète : barre de navigation (panier de 8) selon la version de navbar.html, sans le contenu de page
q0, o0 = mysql_queries(), mongo_ops()
for _ in range(n):
    call('GET', '/cart?custId=c7')
    if label == 'before':
        for k in range(8): call('GET', f'/catalogue/sock-{1 + (7 * 7 + k * 131) % 2000:04d}')
res['barre de navigation (panier de 8)'] = {'appels_api': 9 if label == 'before' else 1,
                                            'mysql_par_appel': round((mysql_queries() - q0 - NZ) / n, 1), 'mongo_par_appel': round((mongo_ops() - o0) / n, 1)}
json.dump(res, open(f'counts-{label}.json', 'w'), indent=1, ensure_ascii=False)
print(json.dumps(res, indent=1, ensure_ascii=False))
