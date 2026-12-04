# Analyse green — spring-boot-realworld-example-app (gothinkster, dernier push juillet 2024)

**Résumé** : 12 constats consolidés · 8 Gaspillage (5 locaux corrigés, 3 CI proposés) · 3 Justifiés (boucle de tags, comptés 3 fois) · 1 À mesurer (CI : échecs, gh absent) · Java 11 / Spring Boot 2.6 / MyBatis / SQLite / GraphQL DGS
**Couverture** : stack (L1) ✔ · flux (L2) ✔ (3/11 chaînes confirmées, 8 fausses pistes `Optional.map`) · couche 3 : non lancée (un paquet) · CI ✔ (green-github-actions, sans stats gh) · connecteur ✔ (5 entités, dont 1 fausse ; tables MyBatis XML non vues)
**Hypothèses** (réponses utilisateur) : migration V2 d'index ajoutée · logs DEBUG MyBatis retirés · cache 60 s sur les tags · feed trié par `created_at desc` (le résultat change, conformément à la spec) · CI : YAML proposé, non appliqué. Tags par article : non répondu, pris < 5 (boucle jugée Justifiée).

## Mesure (Prometheus via Actuator/Micrometer injectés au build du banc, CPU du cgroup, k6 même scénario, JVM chauffée 30 s)

| | Avant | Code (A) | Code + index (B) |
|---|---|---|---|
| CPU / requête à 4 req/s (app + SQLite en processus) | 63,9 ms | 28,6 ms | **22,8 ms (−64 %)** |
| p95 client à 4 req/s | 156 ms | 30 ms | **19 ms** |
| p95 `GET /articles` à 4 req/s | 176 ms | 32 ms | **21 ms** |
| CPU / requête à 12 req/s | 50,4 ms | — | **12,2 ms (−76 %)** |
| p95 `GET /articles` à 12 req/s | 814 ms | — | **16 ms** |
| Requêtes SQL, une requête GraphQL (20 articles × 5 commentaires) | 391 | 43 | 43 |
| Mémoire conteneur | 326 Mo | 355 Mo | 333 Mo (bruit JVM) |

Le nombre de requêtes REST ne bouge pas (déjà groupées par `fillExtraInfo`, 6 par page) : le gain vient du poids de chaque requête.

## Flux

### GET /articles (et requête GraphQL `articles`)
| # | Verdict | Constat | Emplacement |
|---|---|---|---|
| C-012 | Gaspillage, local, corrigé | `queryArticles`, `countArticle`, `findArticlesWithCursor` joignent toujours tags, favoris et users ×2, même sans filtre : lignes multipliées par tags × favoris, puis DISTINCT + tri | ArticleReadService.xml:30 |
| C-011 | Gaspillage, local (migration), appliqué | aucun index sur les colonnes de jointure, filtre et tri | V1__create_tables.sql |
| C-010 | Gaspillage, local, corrigé | mappers MyBatis en DEBUG dans le profil par défaut | application.properties:22-23 |
- Correction : fragment `<sql id="filterJoins">` avec une jointure par filtre présent (`<if test>`) ; `V2__green_indexes.sql` (8 index) ; 2 lignes de log retirées. Instantanés : 9 réponses REST identiques à l'octet près après A ; après B, `/tags` change d'ordre (même ensemble, pas d'ORDER BY) et `/feed` change de contenu (voir plus bas).

### GraphQL : Article.author, Comment.author
| C-009 | Gaspillage, local, corrigé | résolveurs de champ sans DataLoader : `findByUsername` + `isUserFollowing` par article et par commentaire, alors que `ProfileData` (following compris) est dans le localContext | ProfileDatafetcher.java:38,45 |
- Correction : `toProfile(localContext…getProfileData())`. 391 → 43 requêtes SQL, réponse identique à l'octet près.
- Reste structurel (proposé) : `Article.comments` en liste fait 2 requêtes par article (`findByArticleIdWithCursor` + `followingAuthors`) → un `@DgsDataLoader` groupé par ids d'articles.

### GET /articles/feed
- `findArticlesOfAuthors` faisait `LIMIT` sans `ORDER BY` : page arbitraire, rendue visible par l'index. Ajout de `order by A.created_at desc` (accepté) : vérifié contre la base, ce sont bien les plus récents des auteurs suivis.

### GET /tags
| C-008 | Gaspillage, local, corrigé | table entière à chaque appel, sans cache | TagsQueryService.java |
- Correction : cache en mémoire de 60 s dans le service (volatile + échéance), sans dépendance ni configuration.

## CI (.github/workflows/gradle.yml) — proposé, non appliqué
| Règle | Note | Constat | Correction |
|---|---|---|---|
| GHA-03 | 0 | `push` et `pull_request` sur `'**'` : 2 builds par push sur une branche de PR ; README et PNG déclenchent un build | `push: {branches: [master], tags: ['v*']}` + `pull_request: {paths-ignore: ['**.md', '**.png']}` |
| GHA-01 | 0 | pas de `concurrency` | `concurrency: {group: ${{ github.workflow }}-${{ github.ref }}, cancel-in-progress: ${{ github.ref != 'refs/heads/master' }}}` |
| GHA-04 | 0 | pas de `timeout-minutes` (360 min par défaut) | `timeout-minutes: 15` |
| GHA-12 | NV | gh non installé | `gh run list --workflow gradle.yml` |
Conformes : cache Gradle (actions/cache, clé sur `**/*.gradle*`), pas de cron, pas de matrice, ubuntu, checkout minimal.

## Justifiés
- **C-004 à C-006** : boucle sur les tags à la création d'article (findTag, insertTag, insertArticleTagRelation : 3 requêtes par tag, 11 requêtes pour un article à 1 tag). Borné par le nombre de tags (< 5 supposé), écriture rare, dans une transaction ; `tags.name` est maintenant indexé. Commentaire suggéré : `// une requête par tag : quelques tags par article`.

## Hors green, trouvés en route (non corrigés)
- Le feed (`findArticlesOfAuthors`) applique `LIMIT` aux lignes jointes article × tag : une page de 20 ne contient que ~7 articles.
- `spotlessCheck` échoue avant et après sur `DefaultJwtServiceTest.java` (non touché).
- Secret JWT en clair dans `application.properties`.

## Tests
68/68 avant, 68/68 après (Gradle, JDK 11). Instantanés REST et GraphQL comparés à l'octet près (voir ci-dessus pour les deux écarts voulus).

## Limites
Le SQL vit dans `resources/mapper/*.xml`, que detect.py ne lit pas : jointures, index, ORDER BY et tables (follows, tags, article_tags, comments) ont été établis en lecture. Les résolveurs DGS `@DgsData` ne sont pas reconnus comme résolveurs de champ. 8 chaînes sur 11 étaient des `Optional.map`. Mesures sur un poste (Apple Silicon, Docker Desktop), 1 CPU, SQLite dans la JVM.

Connecteur BDD : produit pendant l'audit, non publié ici.
Banc : [bench/](bench/)
