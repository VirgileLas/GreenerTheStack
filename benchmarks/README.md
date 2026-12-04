# GreenerTheStack — benchmarks

[← README principal](../README.md)

3 projets open source peu maintenus, audités avec le plugin, corrigés puis remesurés avec le même scénario de charge (k6 + Prometheus, 1 CPU). Vue graphique : [index.html](index.html) (GitHub n'affiche pas le HTML : l'ouvrir dans un navigateur après clonage).

| Projet | CPU par requête (ou page vue) | Latence p95 client | Capacité | Tests |
|---|---|---|---|---|
| [Flask RealWorld](#flask-realworld) (petit) | 155,9 → **31,5 ms** (−80 %) | 747 → **41 ms** | à 8 req/s : p95 13601 → 47 ms, requêtes perdues 161 → 0, l'original était saturé | 31 → 33 tests verts (+2 tests ajoutés qui échouent sur l'ancien code), 1 échec préexistant inchangé |
| [Spring Boot RealWorld](#spring-boot-realworld) (moyen) | 63,9 → **22,8 ms** (−64 %) | 156 → **19 ms** | à 12 req/s : p95 624 → 15 ms, requêtes perdues 0 → 0, CPU par requête −76 % | 68/68 tests verts avant et après |
| [Sock Shop](#sock-shop) (grand) | 126,3 → **52,8 ms** (−58 %) | 67 → **58 ms** | à 32 pages vues/s : p95 2928 → 591 ms, pages vues perdues 785 → 22, l'original était saturé | carts 24/24, catalogue 5/5 (un cas adapté : le mock rend la page, plus toute la table), front-end 22 verts et 3 en attente : identiques avant et après |

## Flask RealWorld

[gothinkster/flask-realworld-example-app](https://github.com/gothinkster/flask-realworld-example-app) · archivé, dernier push septembre 2022 · Python 3.7 · Flask 1.0 · SQLAlchemy 1.2 · marshmallow 2 · PostgreSQL 15 · commit audité [`4b95fb2`](https://github.com/gothinkster/flask-realworld-example-app/tree/4b95fb2227dfeb5dd1a45d89b2bf48630b93fd28)

Mesures à 4 req/s :

| Route | SQL / appel avant | après | p95 avant | après |
|---|---|---|---|---|
| Liste d'articles | 121 | **9** | 499,7 ms | **49,4 ms** |
| Un article | 9 | **9** | 38,7 ms | **48,7 ms** |
| Commentaires | 18,9 | **4** | 42,3 ms | **28,3 ms** |
| Tags | 1 | **0** | 5,7 ms | **4,8 ms** |

Corrections :

- N+1 caché dans la sérialisation marshmallow de la liste : auteurs et tags chargés par lots (selectinload), compteurs de favoris et d'abonnements en 3 requêtes groupées pour toute la page
- Commentaires : auteurs chargés par lots
- Favoris : 3 requêtes à la fois lentes (produit cartésien) et fausses, corrigées (choix validé)
- limit plafonné à 100, tags d'un nouvel article en une requête et une transaction
- GET /api/tags en cache 60 s (Flask-Caching déjà présent)

Vérifications : 31 → 33 tests verts (+2 tests ajoutés qui échouent sur l'ancien code), 1 échec préexistant inchangé ; 7 instantanés JSON avant/après sur Postgres : identiques hors bugs corrigés (ordre des tags non garanti).

Fichiers : [rapport d'audit](flask/rapport-audit.md) · [diff du code](flask/changements.diff) · [banc](flask/bench/) · [mesures brutes](flask/results/) · [instantanés](flask/snapshots/)

## Spring Boot RealWorld

[gothinkster/spring-boot-realworld-example-app](https://github.com/gothinkster/spring-boot-realworld-example-app) · non archivé, dernier push juillet 2024 · Java 11 · Spring Boot 2.6 · MyBatis · SQLite · GraphQL Netflix DGS · commit audité [`ee17e31`](https://github.com/gothinkster/spring-boot-realworld-example-app/tree/ee17e31aafe733d98c4853c8b9a74d7f2f6c924a)

Mesures à 4 req/s :

| Route | SQL / appel avant | après | p95 avant | après |
|---|---|---|---|---|
| Liste d'articles | 5,9 | **6** | 176,5 ms | **20,8 ms** |
| Feed | 6 | **6** | 26 ms | **15,2 ms** |
| Un article | 4 | **4** | 13,7 ms | **12,8 ms** |
| Commentaires | 2,9 | **3** | 42,5 ms | **14,4 ms** |
| Tags | 1 | **0** | 7 ms | **8,1 ms** |
| Requêtes SQL, une requête GraphQL | 391 | **43** | | |

CPU par requête par étape : avant 63,9 ms → code corrigé 28,6 ms → code + index 22,8 ms.

Corrections :

- Liste d'articles : les 5 jointures ne sont faites que si leur filtre est demandé (−55 % de CPU à elle seule)
- Migration Flyway V2__green_indexes.sql : 8 index sur les colonnes de jointure, de filtre et de tri
- Logs DEBUG de MyBatis retirés du profil par défaut
- GraphQL : l'auteur d'un article ou d'un commentaire n'est plus rechargé élément par élément
- GET /tags en cache 60 s ; feed trié par date décroissante (choix validé)

Vérifications : 68/68 tests verts avant et après ; 9 instantanés REST et 1 GraphQL identiques à l'octet près après les corrections de code ; avec les index, /tags change d'ordre et /feed est trié (choix assumé).

Fichiers : [rapport d'audit](spring/rapport-audit.md) · [diff du code](spring/changements.diff) · [banc](spring/bench/) · [mesures brutes](spring/results/) · [instantanés](spring/snapshots/)

## Sock Shop

[microservices-demo/microservices-demo](https://github.com/microservices-demo/microservices-demo) · archivé, déprécié en décembre 2023 ; 9 dépôts audités, 3 corrigés et mesurés (front-end, catalogue, carts) · Node.js 10 · Express · Go 1.7 · go-kit · MySQL · Java 8 · Spring Boot · MongoDB · RabbitMQ

Mesures à 6 pages vues/s :

| Route | Base / appel avant | après | p95 avant | après |
|---|---|---|---|---|
| Ajout au panier | 43 | **14** | 131,5 ms | **30,9 ms** |
| Panier | 9 | **9** | 53,5 ms | **26,8 ms** |
| Liste du catalogue | 3 | **3** | 84,2 ms | **57,1 ms** |
| Comptage du catalogue | 3 | **1** | 77,6 ms | **68,7 ms** |
| Fiche produit | 3 | **3** | 64,3 ms | **50,5 ms** |
| Tags | 1 | **1** | 56,5 ms | **49,4 ms** |
| Appels API, barre de navigation | 9 | **1** | | |

Corrections :

- carts : le panier est lu une fois par requête, au lieu de 3 à 4 fois via des Supplier réévalués et des arguments de logs debug évalués même DEBUG désactivé ; fusion de paniers en une lecture et une écriture
- carts : index sur Cart.customerId (@Indexed), logs paramétrés
- front-end : la barre de navigation, chargée par toutes les pages, additionne les quantités du panier au lieu d'appeler le catalogue pour chaque article (choix validé : un article retiré du catalogue reste compté)
- front-end : connexions keep-alive vers les services
- catalogue : pagination dans la requête SQL au lieu de charger tout le catalogue puis de le découper ; comptage sans Prepare (3 → 1 aller-retour) ; rows.Close()

Ce que la mesure a nuancé :

- CPU : deux séries de mesures à 6 pages vues/s donnent −55 % et −58 % ; les valeurs absolues varient de 45 % d'une série à l'autre (poste chargé), seul le rapport avant/après est robuste. Les chiffres affichés sont ceux de la seconde série, CPU au repos des conteneurs retiré (3 %).
- À 32 pages vues/s, l'origine perd 785 pages sur 1 920 et la version corrigée commence aussi à saturer (22 perdues). À 24 pages vues/s, l'origine a perdu 38 pages dans un essai et aucune dans un autre : sa limite est autour de 24, celle de la version corrigée entre 24 et 32.
- Pagination du catalogue : MySQL lit toujours 9 887 lignes par appel, avant comme après, car le GROUP BY sur la jointure passe par une table temporaire avant le LIMIT. Le gain est l'envoi (6 produits au lieu de 2 010) et le travail du service. Paginer la table sock dans une sous-requête réduirait aussi les lectures : proposé, non appliqué.
- GET /cart reste à 1 + N opérations Mongo (@DBRef) : imbriquer les articles dans le panier est une migration de données, proposée, non appliquée.
- La CI (9 workflows copiés, sans annulation ni cache) et les pages panier et commande (un appel au catalogue par article, il faut une route par lot) sont proposées, non appliquées.

Ce que ce run a appris sur le skill :

- Version : audit commencé en 1.1.0 ; la 1.2.0, sortie pendant l'audit, donne la même carte sur le code d'origine (43 candidats, 6 chaînes, 3 raccords) : sa nouveauté ne concerne que le Python.
- Les scripts des pages HTML ne sont pas lus : la barre de navigation, meilleur gain du run, a été trouvée en lisant.
- Une I/O cachée dans un Supplier ou dans l'argument d'un log n'est vue que comme un « log concaténé » de faible impact.
- Ni index ni @DBRef détectés pour MongoDB ; les pipelines Travis et Shippable morts produisent 68 constats de CI ; mesure_charge.py ne sait pas mesurer des microservices.
- Score runtime de 94 à 100 sur les dépôts où les corrections ont le plus d'effet : le score compte des règles, pas un impact. Détail : fiches 45 à 59 de AMELIORATIONS-SKILL.md.

Vérifications : carts 24/24, catalogue 5/5 (un cas adapté : le mock rend la page, plus toute la table), front-end 22 verts et 3 en attente : identiques avant et après ; 12 instantanés sur 12 identiques hors identifiants Mongo régénérés par le seed : 11 lectures à travers le front-end et un parcours d'écritures en 10 étapes (ajout, incrément, quantité, retrait, fusion de paniers).

Fichiers : [rapport d'audit](sockshop/rapport-audit.md) · [diff du code](sockshop/changements.diff) · [banc](sockshop/bench/) · [mesures brutes](sockshop/results/) · [instantanés](sockshop/snapshots/)

## Rejouer un banc

Chaque `bench/` attend le dépôt audité cloné à côté de lui, dans le dossier du projet, au commit audité (`<projet>/<dépôt>/`, par exemple `flask/flask-realworld-example-app/`). Appliquer `changements.diff` donne la version « après ».
Puis, dans `<projet>/bench/` : `docker compose up -d --build`, le seed (`seed.py`, voir l'en-tête du fichier) et `python3 measure.py <label> [débit]`. Docker, k6 (lancé en conteneur) et 1 CPU libre suffisent.

Pour un autre projet, le skill fournit les mêmes outils sous une forme générique : `greenerthestack/skills/greenskill-analyser/references/mesure.md`, `scripts/mesure_charge.py`, `assets/bench/`.

Régénérer cette page et la vue HTML : `python3 build.py`.
