# Analyse green — flask-realworld-example-app (gothinkster, archivé 2022)

**Résumé** : 9 constats · 8 Gaspillage (7 locaux corrigés, 1 structurel proposé) · 1 Justifié · 0 À mesurer · Python / Flask / SQLAlchemy 1.2 / marshmallow 2 / Postgres
**Couverture** : stack (L1) ✔ · flux (L2) : 0 chaîne produite par detect.py, N+1 établis en lecture transversale · couche 3 : non lancée (un seul paquet) · CI : **non couverte** (CircleCI + Travis, seul GitHub Actions a un spécialiste ; non détectée par detect.py) · connecteur : 0 entité produite par le script, 8 entités complétées à la main
**Hypothèses** (réponses utilisateur) : corriger les 3 bugs de favoris (le résultat change) · plafonner `limit` à 100 · cache 60 s sur `/api/tags`. Volumes : jeu de données de banc (200 users, 2000 articles, ~30 000 favoris, 4000 abonnements, ~15 000 commentaires).

## Mesure (Prometheus + cgroups, k6 : même scénario avant/après)

Comparaison à 4 req/s (sous la saturation de la version d'origine), 1 CPU pour l'app, Postgres 15 :

| | Avant | Après | Écart |
|---|---|---|---|
| Requêtes SQL / `GET /api/articles` | 121,0 | 9,0 | −93 % |
| Requêtes SQL / `GET …/comments` | 18,9 (croît avec les commentaires) | 4,0 (constant) | −79 % |
| Requêtes SQL / `GET /api/tags` | 1 | ~0 (cache 60 s) | |
| CPU app / requête | 105,5 ms | 24,5 ms | −77 % |
| CPU Postgres / requête | 50,4 ms | 7,0 ms | −86 % |
| **CPU total / requête** | **155,9 ms** | **31,5 ms** | **−80 %** |
| p95 client | 747 ms | 41 ms | |
| RSS app | 57,9 Mo | 54,6 Mo | |

Capacité à 8 req/s : avant, saturation (161 itérations perdues sur 480, p95 13,6 s) ; après, 0 perdue, p95 47 ms, ~0,16 cœur app.

## Flux

### GET /api/articles (et /feed, même sérialisation)
| # | Verdict | Source | Constat | Emplacement |
|---|---|---|---|---|
| C-005 | Gaspillage, local, corrigé | L1 (transversal) | N+1 implicite du sérialiseur : ~6 requêtes par article | articles/views.py:36 |
| C-002 | Gaspillage, local, corrigé | L1 | `len(favoriters.all())` charge tous les favoris pour un nombre | articles/models.py:105 |
| C-003 | Gaspillage + bogue, local, corrigé | L1 | `favorited` : COUNT sur tous les favoris de l'utilisateur, `== 1` | articles/models.py:111 |
| C-004 | Gaspillage + bogue, local, corrigé | L1 | filtre `?favorited=` : produit cartésien avec `users`, filtre sans effet | articles/views.py:35 |

- Chaîne : route `get_articles` (views.py:28) → `@marshal_with(articles_schema)` (many=True, serializers.py:86) → par article : `author` (relation paresseuse, models.py:60) → `user` (profile/models.py:19, via `username`/`bio`/`image`/`email`) → `following` → `is_following` COUNT (profile/models.py:48,31) ; `tagList` (models.py:67) ; `favoritesCount` (models.py:105) ; `favorited` (models.py:111).
- Faits décisifs : lecture seule, aucune dépendance entre articles, regroupement natif SQLAlchemy (`selectinload`) + `IN (ids de la page)`.
- Correction : `selectinload(author→user, tagList)` ; `_prefetch()` calcule en 3 requêtes groupées `favoritesCount`, `favorited`, `following` pour toute la page et les pose sur les instances (les propriétés gardent leur repli unitaire) ; `limit` plafonné à 100. 121 → 9 requêtes, constant quel que soit `limit`.
- Risque : l'ordre de `tagList` peut changer (ni avant ni après il n'y a d'`ORDER BY` ; avant, il suivait l'ordre d'insertion par hasard du plan). Ensembles identiques, vérifié sur 4 instantanés.

### GET /api/articles/<slug>/comments
| C-008 | Gaspillage, local, corrigé | L1 | N+1 auteur → user → following par commentaire, liste non bornée | articles/views.py:143 |
- Correction : `selectinload(Comment.author → user)` + `following` en une requête. 18,9 → 4 requêtes, constant. Instantané identique.

### POST/DELETE /api/articles/<slug>/favorite
| C-001 | Gaspillage + bogue, local, corrigé | L1 | `is_favourite` : `Article.query` sans jointure → produit cartésien article × favoris ; vrai dès le 1er favori, donc `favourite()` n'ajoute plus rien ensuite | articles/models.py:89 |
- Correction : `self.favoriters.filter(UserProfile.id == profile.id).first()`. Test `test_favorites_are_per_article` : échoue sur l'ancien code (`favoritesCount` 0 au lieu de 1).

### POST /api/articles
| C-006 | Gaspillage, local, corrigé | L1 | 1 SELECT par tag + 1 COMMIT par tag nouveau | articles/views.py:48 |
- Correction : un `IN` pour tous les tags, nouveaux tags dans le commit de l'article (une transaction au lieu de N+1). Tag en double dans la requête : toujours dédoublonné (testé).

### GET /api/tags
| C-007 | Gaspillage, local, corrigé | L1 | table entière en objets ORM, sans cache, alors que Flask-Caching est initialisé | articles/views.py:129 |
- Correction : `@cache.cached(timeout=60)` + colonne `tagname` seule. Sans nouvelle dépendance. Cache par processus gunicorn.

## Corrections structurelles proposées (non appliquées)
- **Index** : `tags.tagname` (recherche par nom à chaque création d'article et filtre `?tag=`), `tag_assoc(article)`, `favoritor_assoc(favorited_article)`, `favoritor_assoc(favoriter)`, `followers_assoc(follower)` : Postgres n'indexe pas les clés étrangères. Le dépôt n'a pas de migrations (`Flask-Migrate` installé, dossier `migrations/` absent) : à créer d'abord.
- **`GET /api/articles/<slug>`** : 9 requêtes pour un seul article (borné, non N+1). `_prefetch([article])` le ramènerait à ~7 ; faible enjeu.

## CI
Non couverte (pas de spécialiste CircleCI/Travis). Faits relevés à la lecture, sans verdict : `.travis.yml` cible travis-ci.org (fermé en 2021) avec une matrice 2.7/3.4/3.5/3.6 → 0 minute réellement consommée ; `.circleci/config.yml` : `python:3.6.0`, `pip install` sans cache à chaque push.

## Comportements inhabituels mais justifiés
- **C-009** `BCRYPT_LOG_ROUNDS = 13` (settings.py:13) : ~2× le coût par défaut à chaque login/inscription. Contrainte de sécurité (résistance à la force brute), choix explicite (abaissé à 4 en test). Commentaire suggéré : `# coût volontaire : sécurité des mots de passe`.

## Hors green, trouvés en route (non corrigés)
- `followers_assoc` référence `userprofile.user_id` (non unique) : la table est refusée par Postgres ; contourné dans le banc seulement.
- `GET /api/articles/feed` : 500 sur Postgres (sous-requête sans alias) ; fonctionne sous SQLite.
- `articlesCount = len(data)` (serializers.py:47) : nombre de la page, pas le total (spec RealWorld).
- `ProfileSchema` expose `email` dans les profils publics et les auteurs (fuite de données).
- `test_make_comment_correct_schema` échoue avant et après : écrit pour marshmallow 3, lock en 2.15.3.

## Tests
Avant : 31 ok, 1 échec préexistant. Après : 33 ok (+2 tests `tests/test_green.py`, qui échouent tous deux sur l'ancien code), même échec préexistant. Instantanés JSON Postgres : identiques hors corrections voulues.

## Limites
Fichiers non Python : aucun. Points d'entrée : routes Flask reconnues. detect.py n'a produit aucune chaîne de flux ni entité : les N+1 ont été établis en lecture. Mesures sur un seul poste (Apple Silicon, Docker Desktop), 1 CPU alloué à l'app, mix de routes aléatoire (part de la liste : 52 % avant, 59 % après, ce qui défavorise l'après).

Connecteur BDD : produit pendant l'audit, non publié ici.
Banc : [bench/](bench/) (docker compose up -d ; python3 seed via `docker compose exec app python /bench/seed.py` ; `python3 measure.py <label> [rate]`)
