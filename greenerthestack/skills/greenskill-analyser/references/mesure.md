# Mesurer un gain : instantanés, compteurs, charge

Tiré des deux runs terrain (flask : −80 % de CPU par requête, spring : −64 %). Trois niveaux, du moins cher au plus complet : on s'arrête au premier qui suffit à prouver le gain annoncé.

| Niveau | Prouve | Outil |
|---|---|---|
| 1. Instantanés avant/après | le comportement est préservé | `scripts/snapshots.py` |
| 2. Requêtes SQL ou appels par route | « 121 → 9 requêtes » : stable, indépendant de la machine | log SQL, ou les enveloppes de `assets/bench/` |
| 3. Charge (k6 + cgroup + Prometheus) | CPU par requête, latence, capacité | `scripts/mesure_charge.py` |

Le niveau 1 est **obligatoire** avant toute correction (SKILL.md, étape 8). Le niveau 2 suffit pour un N+1. Le niveau 3 se justifie pour annoncer un pourcentage de CPU, ou quand le gain attendu n'est pas un nombre de requêtes (index, jointures, cache).

## 1. Instantanés

```bash
python3 <skill>/scripts/snapshots.py take http://localhost:8000 <audit>/snap-avant /api/articles?limit=20 /api/tags … -H "Authorization: Token …"
# corrections
python3 <skill>/scripts/snapshots.py take http://localhost:8000 <audit>/snap-apres <mêmes chemins, même en-tête>
python3 <skill>/scripts/snapshots.py diff <audit>/snap-avant <audit>/snap-apres [--ignorer token,updatedAt]
```
- **Sur la vraie base, seedée** (celle de production déclarée, pas la base de test : SQLite et Postgres n'ont pas les mêmes bugs ni le même ordre de fait), avec assez de données pour que les listes paginent.
- **Choisir les chemins** : une URL par route chaude des flux corrigés, avec ses filtres (`?tag=`, `?author=`, `?favorited=`), une page au milieu (`offset`), un élément, et la requête GraphQL s'il y en a (`--post requete.json`).
- **Lire le diff** : « même ensemble, ordre différent » = ordre non garanti (COM-19, PY-14) : le signaler, et demander si un `ORDER BY` doit être posé. Un vrai écart sur une route corrigée = correction à annuler, sauf si c'est un bug corrigé exprès (validé à l'étape 5) : le dire dans le récapitulatif.

## 2. Compteur de requêtes par route

- **Le plus simple** : activer le log SQL (`SQLALCHEMY_ECHO`, `logging.level.org.hibernate.SQL=DEBUG`, `DEBUG=knex:query`, `LogTo` EF Core) et compter pour un appel de la route.
- **Sans toucher au dépôt**, sur toutes les routes à la fois : les enveloppes de `assets/bench/`, qui exposent `sql_queries_total{uri}` et `http_server_requests_seconds{uri}` :
  - **Flask + SQLAlchemy** : `flask_metrics.py` (écouteur `before_cursor_execute`, règle Flask comme `uri`). `APP=module:app gunicorn -w 1 flask_metrics:app`, avec `prometheus_client` en plus.
  - **Spring Boot** : `BenchMetrics.java` (BeanPostProcessor qui enveloppe la DataSource avec `datasource-proxy`, `uri` = `BEST_MATCHING_PATTERN_ATTRIBUTE`), copiée dans la copie du build, avec trois dépendances ajoutées au build : `spring-boot-starter-actuator`, `micrometer-registry-prometheus`, `net.ttddyy:datasource-proxy`. Spring Boot 3 : `jakarta.*` et `requestMatchers` à la place d'`antMatchers`.
  - Autres stacks : même principe, un compteur incrémenté par l'intercepteur SQL de l'ORM et étiqueté par le gabarit de route (jamais l'URL brute : cardinalité).

## 3. Charge

Banc type : un `docker-compose.yml` avec l'application (enveloppée, `cpus: 1`), sa base, et Prometheus (`scrape_interval: 5s`) ; le dépôt monté en lecture seule ou copié au build ; un `seed` qui crée un volume réaliste (2 000 articles, 200 utilisateurs dans les runs terrain) ; `assets/bench/load.js` adapté aux routes chaudes.

```bash
python3 <skill>/scripts/mesure_charge.py avant --projet bench-x --k6 <banc> --conteneurs app,db --rate 4 --out <audit>/mesures
```

**Méthode : ce qui a rendu les chiffres comparables.**
1. **Comparer sous la saturation de la version avant.** Monter le débit jusqu'à la première itération perdue (`k6_iterations_ratees`) de la version *avant*, puis comparer à un débit en dessous (4 req/s sur 1 CPU dans les deux runs). Saturé, le CPU par requête varie de ±15 % d'un run à l'autre (file d'attente, requêtes traitées après la fin de k6) : jamais de comparaison à ce régime. Le script prévient.
2. **Puis la capacité** au débit cible, avant et après : itérations perdues, p95 côté client. C'est là qu'on montre « 161 requêtes perdues → 0 ».
3. **Un changement à la fois quand ils sont de nature différente** : code, puis index (`after-code`, puis `after`). Sinon, impossible d'attribuer le gain ni de justifier une migration (spring : −55 % par le code, −11 points de plus par les index).
4. **Chauffer** : 30 s non mesurées avant chaque run (JVM, caches de requêtes) ; c'est le défaut de `--chauffe`.
5. **Même scénario, même seed, même machine** avant et après ; garder les `result-*.json` et `k6-*.json` bruts avec le rapport.
6. **Base dans le même processus** (SQLite, H2) : le CPU du conteneur couvre l'application et la base ; le dire.

**Pièges d'environnement**
- **Docker Desktop (macOS)** : cAdvisor ne voit que la racine du cgroup ; c'est pourquoi le script lit `cpu.stat` dans chaque conteneur. À écrire dans « Limites ».
- **Spring Boot** : `MANAGEMENT_METRICS_DISTRIBUTION_PERCENTILES_HISTOGRAM_…` en variable d'environnement se lie mal (`percentiles.histogram`) : passer `SPRING_APPLICATION_JSON='{"management.endpoints.web.exposure.include":"prometheus","management.metrics.distribution.percentiles-histogram.http.server.requests":true}'`, et ouvrir `/actuator/**` à la sécurité (fait par `BenchMetrics.java`).
- **Vieux projets Python** : partir du lockfile (`Pipfile.lock`, `poetry.lock`) et de l'image `python:<version du lock>-slim` ; sur arm64, `setuptools<46` (markupsafe 1.0), `psycopg2-binary>=2.9`, `bcrypt>=3.2`.

## Ce qu'on n'annonce pas

Pas de conversion en kWh ni en gCO₂e sans mesure d'énergie (RAPL, Scaphandre) : les gains sont en requêtes, en temps CPU et en latence, et le rapport le dit. À volume constant, l'énergie suit le temps CPU, mais le facteur dépend de la machine.
