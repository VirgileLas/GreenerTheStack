"""Instantanés des écritures du panier : un parcours fixe, le panier relu après chaque étape (paniers du seed).
Usage : python3 flows.py <dossier>  → <dossier>/flows.json. Les « id » Mongo changent d'un run à l'autre."""
import json, sys, urllib.request
F, C = 'http://localhost:8079', 'http://localhost:8082'
def call(m, url, body=None):
    r = urllib.request.Request(url, method=m, data=json.dumps(body).encode() if body else None, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(r) as x:
        return x.status, x.read().decode()
steps = [('ajout nouvel article', 'POST', f'{F}/cart?custId=z1', {'id': 'sock-0005'}, 'z1'),
         ('ajout même article', 'POST', f'{F}/cart?custId=z1', {'id': 'sock-0005'}, 'z1'),
         ('ajout second article', 'POST', f'{F}/cart?custId=z1', {'id': 'sock-0006'}, 'z1'),
         ('quantité à 4', 'POST', f'{F}/cart/update?custId=z1', {'id': 'sock-0006', 'quantity': 4}, 'z1'),
         ('retrait', 'DELETE', f'{F}/cart/sock-0005?custId=z1', None, 'z1'),
         ('ajout dans un panier de 8', 'POST', f'{F}/cart?custId=c21', {'id': 'sock-0007'}, 'c21'),
         ('incrément dans un panier de 8', 'POST', f'{F}/cart?custId=c22', {'id': f'sock-{1 + (22 * 7) % 2000:04d}'}, 'c22'),
         ('fusion c24 ← c23', 'GET', f'{C}/carts/c24/merge?sessionId=c23', None, 'c24'),
         ('panier fusionné supprimé', None, None, None, 'c23'),
         ("fusion d'un panier vide", 'GET', f'{C}/carts/c25/merge?sessionId=z-vide', None, 'c25')]
out = []
for name, m, url, body, cust in steps:
    st = call(m, url, body)[0] if m else None
    items = json.loads(call('GET', f'{C}/carts/{cust}/items')[1])
    out.append({'etape': name, 'statut': st, 'panier': [{k: v for k, v in i.items() if k != 'id'} for i in items]})
json.dump(out, open(f'{sys.argv[1]}/flows.json', 'w'), indent=1, ensure_ascii=False)
print(len(out), 'étapes')
