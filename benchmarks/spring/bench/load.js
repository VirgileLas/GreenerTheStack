// Scénario identique avant/après : RATE req/s (4 par défaut) pendant DUR (60 s), lectures authentifiées.
import http from 'k6/http';
import { check } from 'k6';
const B = 'http://app:8080';
export const options = {
  scenarios: { mix: { executor: 'constant-arrival-rate', rate: __ENV.RATE ? +__ENV.RATE : 4, timeUnit: '1s',
                      duration: __ENV.DUR || '60s', preAllocatedVUs: 50 } },
  summaryTrendStats: ['avg', 'p(95)', 'max'],
};
export function setup() {
  const r = http.post(`${B}/users/login`, JSON.stringify({ user: { email: 'user1@bench.io', password: 'bench' } }),
    { headers: { 'Content-Type': 'application/json' } });
  return { h: { headers: { Authorization: `Token ${r.json('user.token')}` } } };
}
export default function ({ h }) {
  const x = Math.random(), n = 1 + Math.floor(Math.random() * 2000);
  let url;
  if (x < 0.45) url = `/articles?limit=20&offset=${Math.floor(Math.random() * 1980)}`;
  else if (x < 0.60) url = '/articles/feed';
  else if (x < 0.75) url = `/articles/article-${n}`;
  else if (x < 0.90) url = `/articles/article-${n}/comments`;
  else url = '/tags';
  check(http.get(B + url, h), { '200': (r) => r.status === 200 });
}
