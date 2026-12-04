// Banc Sock Shop : RATE pages vues par seconde (2 par défaut) pendant DUR, à travers le front-end.
// Une itération = les appels API qu'une page fait dans le navigateur, d'après les scripts des pages HTML :
// la barre de navigation (toutes les pages), puis le contenu de la page.
// NAVBAR=avant : navbar.html d'origine, GET /cart puis un GET /catalogue/{id} par article du panier.
// NAVBAR=apres : navbar.html corrigée, GET /cart seulement. Le reste du scénario est identique.
import http from 'k6/http';
import { check } from 'k6';
const B = 'http://front-end:8079', APRES = __ENV.NAVBAR === 'apres';
const TAGS = ['brown', 'geek', 'formal', 'blue', 'skin', 'red', 'action', 'sport', 'black', 'magic', 'green'];
export const options = {
  scenarios: { pages: { executor: 'constant-arrival-rate', rate: +(__ENV.RATE || 2), timeUnit: '1s',
                        duration: __ENV.DUR || '60s', preAllocatedVUs: 100 } },
  summaryTrendStats: ['avg', 'p(95)', 'max'],
  // un seuil toujours vrai par route : force k6 à exporter la latence de chaque route dans le résumé
  thresholds: Object.fromEntries(['GET /cart', 'GET /catalogue/{id}', 'GET /catalogue', 'GET /catalogue/size', 'GET /tags',
    'POST /cart'].flatMap((n) => [[`http_req_duration{name:${n}}`, ['max>=0']], [`http_reqs{name:${n}}`, ['count>=0']]])),
};
const ok = (r) => check(r, { '2xx': (x) => x.status >= 200 && x.status < 300 });
const get = (path, name) => { const r = http.get(B + path, { tags: { name } }); ok(r); return r; };
const sock = () => `sock-${String(1 + Math.floor(Math.random() * 2000)).padStart(4, '0')}`;
function navbar(cust) {
  const items = get(`/cart?custId=${cust}`, 'GET /cart').json() || [];
  if (!APRES) http.batch(items.map((e) => ['GET', `${B}/catalogue/${e.itemId}`, null, { tags: { name: 'GET /catalogue/{id}' } }])).forEach(ok);
}
export default function () {
  const cust = `c${1 + Math.floor(Math.random() * 300)}`, x = Math.random();
  navbar(cust);
  if (x < 0.30) get('/catalogue?size=5', 'GET /catalogue');                                   // accueil
  else if (x < 0.60) {                                                                        // catégorie
    const tags = Math.random() < 0.3 ? `&tags=${TAGS[Math.floor(Math.random() * 11)]}` : '';
    get(`/catalogue/size?${tags.slice(1)}`, 'GET /catalogue/size');
    get('/tags', 'GET /tags');
    get(`/catalogue?page=${1 + Math.floor(Math.random() * (tags ? 30 : 300))}&size=6${tags}`, 'GET /catalogue');
  } else if (x < 0.85) {                                                                      // fiche produit
    get(`/catalogue/${sock()}`, 'GET /catalogue/{id}');
    get(`/catalogue?sort=id&size=3&tags=${TAGS[Math.floor(Math.random() * 11)]}`, 'GET /catalogue');
  } else {                                                                                    // ajout au panier
    ok(http.post(`${B}/cart?custId=${cust}`, JSON.stringify({ id: sock() }),
      { headers: { 'Content-Type': 'application/json' }, tags: { name: 'POST /cart' } }));
  }
}
