// Banc green audit : scénario k6 identique avant et après. RATE req/s (4 par défaut) pendant DUR (60 s).
// À adapter : BASE, la connexion (setup) et ROUTES, pondérées comme le trafic réel (réponses de l'étape 0).
import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.BASE || 'http://app:8000';
const N = 2000; // éléments créés par le seed
const ROUTES = [ // [poids, chemin] : les routes chaudes des flux jugés
  [0.60, () => `/api/articles?limit=20&offset=${Math.floor(Math.random() * (N - 20))}`],
  [0.15, (n) => `/api/articles/article-${n}`],
  [0.15, (n) => `/api/articles/article-${n}/comments`],
  [0.10, () => '/api/tags'],
];

export const options = {
  scenarios: { mix: { executor: 'constant-arrival-rate', rate: +(__ENV.RATE || 4), timeUnit: '1s',
                      duration: __ENV.DUR || '60s', preAllocatedVUs: 50 } },
  summaryTrendStats: ['avg', 'p(95)', 'max'],
};

export function setup() { // connexion d'un utilisateur du seed ; retirer si les routes sont publiques
  const r = http.post(`${BASE}/api/users/login`, JSON.stringify({ user: { email: 'user1@bench.io', password: 'bench' } }),
    { headers: { 'Content-Type': 'application/json' } });
  return { h: { headers: { Authorization: `Token ${r.json('user.token')}` } } };
}

export default function ({ h }) {
  let x = Math.random(), i = 0;
  while (i < ROUTES.length - 1 && x >= ROUTES[i][0]) x -= ROUTES[i++][0];
  check(http.get(BASE + ROUTES[i][1](1 + Math.floor(Math.random() * N)), h), { '200': (r) => r.status === 200 });
}
