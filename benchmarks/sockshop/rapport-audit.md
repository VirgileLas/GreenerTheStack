# Audit green — Sock Shop (microservices-demo, 9 dépôts)

## Score global : 85/100 — Solide

**Score partiel** : 19 spécialistes exécutés sur 29. Docker (9 dépôts) et Terraform (microservices-demo) n'ont pas de spécialiste dans ce plugin et sont absents du calcul.
Domaines notés : ci, repo, runtime, tests.

**Résumé** : 178 constats · 86 Gaspillage (32 locaux, 3 structurels, 50 CI, 1 tests) · 77 Justifiés (dont 68 constats sur des pipelines Travis et Shippable qui ne tournent plus) · 13 À mesurer · 2 faux positifs · Go, Java (Spring Boot 2.0), Node.js (Express), MySQL, MongoDB, RabbitMQ.

**Hypothèses**
- Sock Shop est une démonstration sans trafic réel : le poids des flux suit le parcours d'achat standard (accueil, catégorie, fiche produit, panier), pas des mesures de production.
- Volumes retenus pour le banc, validés par l'utilisateur : 2 000 produits, 5 000 paniers, 8 articles par panier actif.
- Barre de navigation : compter les quantités du panier sans interroger le catalogue est accepté, y compris pour un article dont le produit a disparu du catalogue (choix validé).

## Périmètre et scores

| Dépôt | Type | Stack | Score | runtime | ci | tests | repo | Non couverts |
|---|---|---|---|---|---|---|---|---|
| front-end | frontend, api | Node 10, Express | 80 | 94 | 71 | 62 | 88 | Docker |
| catalogue | api | Go 1.7, go-kit, MySQL | 79 | 95 | 66 | — | 67 | Docker |
| carts | api | Java 8, Spring Boot 2.0, MongoDB | 86 | 97 | 66 | — | 100 | Docker |
| orders | api | Java 8, Spring Boot, MongoDB | 90 | 98 | 74 | — | 100 | Docker |
| user | api | Go, go-kit, MongoDB (mgo) | 88 | 100 | 66 | — | 100 | Docker |
| payment | api | Go, go-kit | 82 | 100 | 68 | — | 67 | Docker |
| shipping | api | Java 8, Spring Boot, RabbitMQ | 90 | 100 | 72 | — | 100 | Docker |
| queue-master | api | Java 8, Spring Boot, RabbitMQ | 88 | 100 | 68 | — | 100 | Docker |
| microservices-demo | iac | manifestes de déploiement | 82 | 100 | 67 | — | 75 | Docker, Terraform |

Le score runtime reste haut (94 à 100) alors que les gaspillages les plus coûteux sont là : il compte des règles en échec, pas un impact.

## Flux (du plus fréquent au moins fréquent)

### Toutes les pages : barre de navigation → GET /cart → N × GET /catalogue/{id}

| # | Verdict | Source | Constat | Emplacement |
|---|---|---|---|---|
| C-175 | Gaspillage, local | L1 (transversal) | un appel au catalogue par article du panier, réponse non lue | `front-end/public/navbar.html:218` |
| C-168 | Gaspillage, local | L1 (transversal) | panier cherché par `customerId` sans index | `carts/…/repositories/CartRepository.java:13` |
| C-167 | Gaspillage, structurel | L1 (transversal) | `@DBRef` : une requête Mongo par article à chaque lecture du panier | `carts/…/entities/Cart.java:19` |
| C-172 | Gaspillage, local | L1 (transversal) | une connexion TCP par appel du front vers un service | `front-end/helpers/index.js:99` |

- Chaîne : `navbar.html:212` `$.getJSON('/cart')` → `front-end/api/cart/index.js:15` → `carts` `ItemsController.java:40` → `CartResource.java:30` `findByCustomerId` → `Cart.java:19` (1 requête par article) ; puis, par article, `navbar.html:218` → `front-end/api/catalogue/index.js:17` → `catalogue/service.go:154` (1 requête SQL à 2 jointures).
- Faits décisifs : les N appels partent en parallèle du navigateur, vers la même route ; la réponse n'est pas lue, seul le succès compte ; le panier porte déjà `quantity`.
- Correction C-175 : additionner `element.quantity`. Gain : 1 + N → 1 appel API par page vue. Risque : un article dont le produit a été retiré du catalogue est compté (validé).
- Correction C-168 : `@Indexed` sur `Cart.customerId`. Gain : parcours de toute la collection → accès par index.
- Correction C-172 : agent HTTP keep-alive global. Gain : connexions réutilisées entre le front et les services.
- C-167, structurel, proposé : imbriquer les articles dans le document `cart` (migration des données, la collection `item` et son exposition REST disparaissent). Gain : 1 + N → 1 requête par lecture.

### Accueil, catégorie, fiche produit, panier : GET /catalogue

| # | Verdict | Source | Constat | Emplacement |
|---|---|---|---|---|
| C-169 | Gaspillage, local | L1 (transversal) | toute la table chargée puis paginée en mémoire | `catalogue/service.go:96` et `:109` |
| C-170 | Gaspillage, local | L1 (transversal) | `Prepare` + `QueryRow` + `Close` à chaque comptage | `catalogue/service.go:131` |
| C-093 | Gaspillage, local | L1 | `rows` jamais fermé | `catalogue/service.go:187` |
| C-089 à C-092 | Justifié | L1 | concaténation en boucle, bornée par le nombre de tags | `catalogue/service.go:79` |

- Chaîne : `index.html:186` `/catalogue?size=5` → `front-end/api/catalogue/index.js:17` → `catalogue/transport.go` `decodeListRequest` → `service.go:96` `SELECT … GROUP BY id` sans `LIMIT` → `service.go:109` `cut()`.
- Faits décisifs : les pages demandent 3 à 6 produits ; `ORDER BY ?` reçoit le nom de colonne en paramètre lié, donc trie sur une constante : l'ordre vient du `GROUP BY` (clé primaire).
- Correction C-169 : `LIMIT ? OFFSET ?` dans la requête, avec `ORDER BY` explicite sur l'identifiant pour garder l'ordre actuel. Gain mesuré : MySQL envoie la page au service (6 produits au lieu de 2 010) et le service ne décode plus tout le catalogue. Les lignes lues par MySQL ne baissent pas (9 887 par appel avant et après) : le `GROUP BY` sur la jointure passe par une table temporaire avant le `LIMIT` (`EXPLAIN` : `Using temporary; Using filesort`). Pour les réduire aussi, il faudrait paginer `sock` dans une sous-requête avant la jointure : proposé, non appliqué.
- Correction C-170 : `QueryRow` direct. Gain mesuré : 3 → 1 aller-retour MySQL par `GET /catalogue/size` sans tag (avec tags, le pilote prépare toujours la requête : 3 allers-retours).

### Ajout, retrait, fusion : POST et DELETE /carts/{id}/items, GET /carts/{id}/merge

| # | Verdict | Source | Constat | Emplacement |
|---|---|---|---|---|
| C-001, C-002 | Gaspillage, local | L2+L3 | panier relu 3 à 4 fois par requête | `carts/…/item/FoundItem.java:24` et `:31` |
| C-003, C-004, C-006 | Gaspillage, local | L1 | l'argument d'un log `debug` exécute une lecture ou une écriture Mongo | `CartContentsResource.java:31`, `:39`, `ItemsController.java:51` |
| C-087, C-088 | Gaspillage, local | L2 | fusion : 2 lectures et 1 écriture du panier par article | `carts/…/cart/CartResource.java:39` |
| C-005, C-007 à C-010 | Gaspillage, local (faible) | L1 | message de log concaténé alors que DEBUG est désactivé | `ItemsController.java`, `CartsController.java:37` |

- Chaîne (ajout) : `front-end/api/cart/index.js:90` → `ItemsController.java:48` `hasItem()` → `FoundItem.java:30` lecture 1 → `FoundItem.java:34` log, lecture 2 → `ItemsController.java:51` log, `save` de l'article 1 → `CartContentsResource.java:31` log, lecture 3 et `save` 2 → `:32` lecture 4, `save` 3, `save` du panier.
- Faits décisifs : tout passe par des `Supplier` réévalués à chaque `get()` ; les arguments des logs sont évalués même quand DEBUG est désactivé ; les `save` répétés réécrivent le même document.
- Correction : une lecture du panier par requête, un `save` de l'article, un `save` du panier ; logs paramétrés. Gain : 8 + 4N → 3 + N opérations Mongo par ajout (N = articles du panier), comptées dans le code puis mesurées.

### Pages panier et commande : N × GET /catalogue/{id}

C-173 (`basket.html:372`) et C-174 (`customer-order.html:217`) : Gaspillage, **structurel**. Le nom et l'image sont réellement lus. Il faut une route par lot dans `catalogue` (`GET /catalogue?ids=…`) et un seul appel par page. Gain : N → 1 appel. Proposé, non appliqué.

### Commande : POST /orders

- C-013 à C-022, Gaspillage, local, proposé : `toString()` des corps HTTP et de la commande dans des logs `debug` (`AsyncGetService.java:58-90`, `OrdersController.java:115-118`).
- C-176, Gaspillage, local, proposé : `findByCustomerId` sans index sur les commandes (`CustomerOrderRepository.java:16`).
- C-011, C-012, Justifié : logs INFO du paiement, réellement écrits.
- Non appliqués : le flux commande demande 4 services de plus dans le banc et n'a pas été mesuré.

## Corrections appliquées et vérification

**Version du skill.** L'audit a commencé avec greenerthestack 1.1.0. La 1.2.0 (installée, identique au dossier source) est sortie pendant l'audit : la carte a été refaite sur le code d'origine avec cette version, même résultat (43 candidats, 6 chaînes, 3 raccords). La nouveauté de la 1.2.0, l'analyse syntaxique du Python, ne touche pas Sock Shop, dont le code de production est en Go, Java et JavaScript. Faits et verdicts restent valables.

**Corrections appliquées** (diff : `changements.diff`) :
- carts : le panier est lu une fois par requête, au lieu de 3 à 4 fois via des `Supplier` réévalués et des arguments de logs `debug` évalués même DEBUG désactivé ; fusion de paniers en une lecture et une écriture ; `@Indexed` sur `Cart.customerId` ; logs paramétrés.
- catalogue : pagination dans la requête SQL, `rows.Close()`, comptage sans `Prepare`.
- front-end : barre de navigation sans appel au catalogue par article (choix validé) ; connexions keep-alive vers les services.

**Tests**, avant et après, sans échec :

| Dépôt | Avant | Après |
|---|---|---|
| carts (JUnit, Maven) | 24/24 | 24/24 |
| catalogue (`go test`) | 5/5 | 5/5, un cas adapté : le mock rend la page, plus toute la table |
| front-end (mocha) | 22 verts, 3 en attente | 22 verts, 3 en attente |

**Comportement.** 12 instantanés sur 12 identiques : 11 lectures à travers le front-end (accueil, catégories avec et sans tags, page au-delà de la fin, comptages, fiche produit, tags, panier) et un parcours d'écritures en 10 étapes (ajout, incrément, second article, changement de quantité, retrait, ajout et incrément dans un panier de 8, fusion, fusion d'un panier vide), le panier relu après chaque étape. Seuls diffèrent les identifiants Mongo des articles, régénérés par chaque seed.

**Accès en base par appel**, comptés avec les compteurs des bases (MySQL : `Questions` + `Com_stmt_prepare` + `Com_stmt_close` ; Mongo : `opcounters`), 10 appels séquentiels par route, panier de 8 articles :

| Route | Avant | Après |
|---|---|---|
| `POST /cart`, nouvel article | 40 opérations Mongo | **11** |
| `POST /cart`, article déjà présent | 56 opérations Mongo | **12** |
| Barre de navigation, par page vue | 9 appels API, 24 allers-retours MySQL, 9 opérations Mongo | **1 appel API, 0 MySQL, 9 Mongo** |
| `GET /catalogue/size` | 3 allers-retours MySQL | **1** |
| `GET /catalogue` (liste) | 3 allers-retours, 9 887 lignes lues, 2 010 produits envoyés | 3 allers-retours, 9 887 lignes lues, **6 produits envoyés** |
| `GET /cart` | 9 opérations Mongo (1 + 1 par article, `@DBRef`) | 9 (correction structurelle proposée, non appliquée) |

**Charge** (k6, une itération = les appels API d'une page vue ; CPU de chaque conteneur dans son cgroup, CPU au repos retiré ; `results/`) :

| | Avant | Après |
|---|---|---|
| CPU par page vue, 6 pages/s (5 conteneurs) | 126,3 ms | **52,8 ms** (−58 %) |
| dont front-end / catalogue / carts | 38,8 / 23,3 / 26,6 ms | 12,2 / 2,0 / 20,1 ms |
| dont MySQL / Mongo | 29,2 / 8,5 ms | 14,7 / 3,8 ms |
| Appels API par page vue | 11,1 | **2,9** |
| Allers-retours MySQL par page vue | 39,6 | **4,6** |
| p95 client à 6 pages/s | 67 ms | 58 ms |
| 32 pages/s : pages perdues | 785 | **22** |
| 32 pages/s : p95 client | 2 928 ms | **591 ms** |

Une première série au même débit avait donné 226 → 101 ms (−55 %) : le poste était chargé (charge moyenne 14,7 pour 10 cœurs). Seul le rapport avant/après est robuste, pas les valeurs absolues. À 32 pages/s la version corrigée commence aussi à saturer : sa capacité est entre 24 et 32 pages vues/s.

**Banc** (`bench/`) :
- Les 3 services du parcours catalogue et panier et leurs 2 bases, 1 CPU par service. Données : 2 010 produits (les 10 de la démo et 2 000 générés), 5 000 paniers dont 300 actifs à 8 articles.
- Une itération k6 rejoue les appels API d'une page vue : la barre de navigation, puis l'accueil, une catégorie, une fiche produit ou un ajout au panier.
- Le HEAD de carts ne démarre pas : le passage à Spring Boot 2.0.4 (commit 16b28bc, 2020) garde des dépendances faites pour Spring Boot 1. Le banc revient à Spring Boot 1.4.4 (2 lignes), avant comme après.
- MySQL 5.7 et Mongo 3.4 d'origine n'ont pas d'image arm64 : MySQL 8.0 (le pilote Go de 2017 ne gère pas l'authentification de MySQL 8.4) et Mongo 4.4.

**Lacunes du skill relevées** (fiches 45 à 59 de `AMELIORATIONS-SKILL.md`) :
- les scripts des pages HTML ne sont pas lus : la correction au meilleur rapport gain/effort, la barre de navigation, a été trouvée en lisant ;
- l'I/O cachée dans un `Supplier` ou dans l'argument d'un log n'est vue que comme un « log concaténé » de faible impact ;
- ni index ni `@DBRef` détectés pour MongoDB ;
- les pipelines Travis et Shippable morts produisent 68 constats de CI ;
- `mesure_charge.py` ne fonctionne pas sur des microservices : le banc a été écrit à côté ;
- le score runtime (94 à 100) ne reflète pas l'impact des corrections.

## Usages de la stack hors flux

- C-171, Gaspillage, local, proposé : `console.log` du corps complet des réponses à chaque requête du front (`front-end/api/cart/index.js:78`, `api/orders/index.js`). Choix d'exploitation, non appliqué.
- C-177, Justifié : `ioutil.ReadAll` du corps d'une autorisation de paiement (`payment/transport.go:63`), quelques octets.
- C-094, C-095, Justifié : `UpsertId` en boucle à la création d'un compte (`user/db/mongodb/mongodb.go:146`, `:164`), 0 ou 1 élément.

## CI, tests et hygiène des dépôts

Chaque dépôt a un workflow GitHub Actions `ci` d'un seul job, déclenché à chaque push et à chaque pull request. Pas d'historique des runs (`gh` absent) : aucun gaspillage n'est chiffré.

| Règle | Dépôts | Constat | Correction |
|---|---|---|---|
| CI-01 | 9 | aucun bloc `concurrency` : un nouveau push n'annule pas le run en cours | `concurrency: {group: ${{ github.workflow }}-${{ github.ref }}, cancel-in-progress: true}` |
| CI-03 | 9 | `push` et `pull_request` sur toutes les branches : deux runs par commit d'une branche avec PR | `push: {branches: [master]}` |
| CI-04 | 9 | aucun `timeout-minutes` | `timeout-minutes: 20` |
| CI-11 | 9 | 2 à 5 `docker build` par run, sans cache | `docker/build-push-action` récent avec `cache-from` et `cache-to: type=gha` |
| CI-02 | 6 | dépendances Maven, Go ou npm retéléchargées à chaque run | `actions/setup-java` ou `setup-go` récents avec `cache`, ou `actions/cache` sur `~/.m2` |
| CI-08 | 8 | même cycle Maven rejoué 3 à 4 fois, tests lancés deux fois | un seul `mvn verify` |

- **Pipelines résiduels** : `.travis.yml` (8 dépôts) et `shippable.yml` (front-end) décrivent le même pipeline. travis-ci.org est arrêté depuis 2021 et Shippable est fermé : jugés Justifiés (aucun run), à supprimer.
- **Tests (front-end)** : TEST-E4, Gaspillage : rien n'interdit le réseau par défaut dans la suite mocha (`nock.disableNetConnect()`). TEST-B4, B5, F4 : À mesurer, ils visent l'infrastructure E2E qu'aucun workflow ne lance.
- **Hygiène** : `front-end/public/img/rugby_socks.jpg` pèse 6,1 Mo (REPO-02, à recompresser) ; `microservices-demo/openapi/package.json` sans lockfile (REPO-03) ; `vendor/` signalé dans catalogue et payment est un faux positif (manifeste gvt seul).

## Actions prioritaires

1. **carts : lire le panier une fois par requête** — P1 · S · 8 + 4N → 3 + N opérations Mongo par ajout · appliqué.
2. **front-end : barre de navigation sans appel au catalogue** — P1 · S · 1 + N → 1 appel par page vue · appliqué.
3. **catalogue : pagination en SQL** — P1 · S · 2 010 produits → 6 envoyés au service par appel (lignes lues par MySQL inchangées) · appliqué.
4. **carts : index sur `customerId`** — P1 · S · parcours complet → index · appliqué.
5. **front-end : keep-alive vers les services** — P2 · S · appliqué.
6. **CI : `concurrency`, déclencheurs ciblés, délai maximal** — P1 · S · 9 dépôts, +2,1 à +2,4 pts chacun · proposé.
7. **CI : cache des dépendances et des images** — P1 · S · proposé.
8. **catalogue : route par lot `?ids=`** pour les pages panier et commande — P2 · M · structurel, proposé.
9. **carts : articles imbriqués au lieu de `@DBRef`** — P2 · M · structurel, proposé.
10. **orders : index sur `customerId`, logs paramétrés** — P2 · S · proposé.

## Patterns systémiques

CI-01, CI-03, CI-04 et CI-11 échouent dans les 9 dépôts, CI-08 dans 8, CI-02 dans 6 : les workflows sont des copies. Un workflow réutilisable (`workflow_call`) dans microservices-demo, appelé par chaque dépôt, corrige tout en un endroit.

## Comportements inhabituels mais justifiés

- `catalogue/service.go:79` : concaténation SQL en boucle, bornée par les tags de la requête.
- `user/db/mongodb/mongodb.go:146` : un upsert par carte, 0 ou 1 carte. Commentaire suggéré : `// une carte au plus à la création : pas de Bulk`.
- `orders/…/OrdersController.java:84` : concaténation dans un log INFO, réellement écrit.

## À mesurer

- CI-12 (9 dépôts) : échecs et relances. `gh run list --limit 200 --json conclusion,createdAt,updatedAt`.
- C-178, `user/db/mongodb/mongodb.go:232` : listes complètes `/customers`, `/cards`, `/addresses`. Compter leurs appels dans les logs d'accès.
- TEST-B4, B5, F4 (front-end) : fréquence réelle des E2E.

## Limites

- Fréquence supposée : le poids des flux vient d'hypothèses, pas de mesures de trafic.
- Score = comptage de règles par domaine, pas un impact ; comparable seulement sur les mêmes domaines notés.
- Résolution des appels par nom, sans types ; pas d'analyse de la base au-delà des index.
- Gains en requêtes, en CPU et en latence, sans conversion en énergie ni en carbone.
- Les scripts des pages HTML (`<script>` en ligne) ne sont pas analysés par `detect.py` : les appels en boucle de `navbar.html`, `basket.html` et `customer-order.html` ont été trouvés en lisant.
- go-kit : les chaînes Go s'arrêtent au service, aucun point d'entrée raccordé pour catalogue, user et payment.
- Couche 3 : 18 appels HTTP raccordés sur 31, 7 sans URL lisible, 6 sans route trouvée ; 1 envoi de message sur 2 raccordé.
- Connecteur : catalogue et user (Go, sans `go.mod`) ne sont pas reconnus comme services, 35 accès non attribués.
- Mesure : MySQL 8.4 et Mongo 4.4 à la place de MySQL 5.7 et Mongo 3.4 (pas d'image arm64), Docker Desktop sur macOS, 1 CPU par service.

## Points forts

- `user` charge les adresses et les cartes par `$in` (`mongodb.go:254`, `:274`), sans N+1.
- `orders` lance ses 4 appels sortants en parallèle (`OrdersController.java:62-73`).
- Les trois services du parcours exposent déjà des métriques Prometheus par route.
- `orders` a un cache Maven dans son workflow.

Connecteur BDD : produit pendant l'audit, non publié ici.
Banc : [bench/](bench/)
