# GreenerTheStack

**Un plugin pour Claude Code qui relit un projet comme un développeur attentif à la sobriété : il trouve ce qui gaspille, il explique pourquoi, et il corrige sans changer le comportement.**

*Nuit de l'Info 2026 · Défi : SALVIA DÉVELOPPEMENT · Équipe : [Il se passe quelque chose](https://www.nuitdelinfo.com/equipes/01a21a06-2173-7847-b571-1810ca2a9293)*

> En une phrase : faire en sorte que chaque requête, chaque build et chaque test qui tourne pour rien soit repéré, expliqué et corrigé, avec une mesure à l'appui.

**Sur trois projets open source réels : −80 %, −64 % et −58 % de CPU par requête ou par page vue**, sans changer le comportement (tests verts, instantanés identiques). Détail dans [benchmarks/](benchmarks/README.md).

---

## Sommaire

- [Le problème](#le-problème)
- [L'idée](#lidée)
- [Ce qui le rend différent](#ce-qui-le-rend-différent)
- [Résultats mesurés](#résultats-mesurés)
- [Installation](#installation)
- [Utilisation](#utilisation)
- [Ce que contient le plugin](#ce-que-contient-le-plugin)
- [Ce qu'il sait voir](#ce-quil-sait-voir)
- [Méthode](#méthode)
- [Le score /100](#le-score-100)
- [Évaluation](#évaluation)
- [Limites](#limites)
- [Développement](#développement)

---

## Le problème

Une bonne partie de l'énergie consommée par le numérique se perd dans du code qui fonctionne… mais qui travaille pour rien :

- un écran qui charge 50 commandes **une par une** au lieu d'une seule fois ;
- une base de données interrogée **dans une boucle**, ou parcourue en entier faute d'**index** ;
- une intégration continue qui **reconstruit et reteste tout** à chaque modification, même pour une virgule dans la doc.

Ce gaspillage ne se voit pas en relecture de code : il est caché entre les fichiers, entre le front et le serveur, dans la sérialisation, ou dans les pipelines. Les linters classiques le voient ligne par ligne, rarement à travers un flux.

## L'idée

Un **skill**, pour Claude, c'est un savoir-faire qu'on lui donne : des instructions et quelques outils. GreenerTheStack lui apprend à mener un **audit de sobriété** en quatre temps :

1. **Repérer.** Des scripts parcourent le code et signalent les endroits suspects, d'un simple fichier jusqu'à un projet de plusieurs services, du front à la base de données.
2. **Établir les faits.** Des sous-skills spécialisés vérifient chaque piste : usages du langage, enchaînements d'appels à travers les fichiers et les services, pipelines de CI, suite de tests.
3. **Juger.** Un seul « juge » tranche chaque cas : **Gaspillage**, **Justifié** (inhabituel, mais nécessaire), ou **À mesurer**. Quand il lui manque une information (volumes, fréquence réelle, contrainte externe), il pose la question au lieu de deviner.
4. **Corriger et prouver.** Il applique les corrections locales, vérifie que le comportement n'a pas changé (tests et instantanés avant/après), et mesure le gain.

```
Faits, par des sous-skills                                       Juge
  scan des dépôts         profil, hygiène                   ─┐
  greenskill-stack        couche 1 : usages de la stack     ─┤
  greenskill-flux         couches 2 et 3 : flux             ─┼─→ consolidation → jugement → questions → score /100 → rapport → correction
  green-ci                CI, tous outils                   ─┤
  green-test-node         sobriété des tests Node.js        ─┘
  greenskill-connecteur   inventaire des accès en base (livrable JSON pour un autre outil)
```

## Ce qui le rend différent

- **Il juge, il ne se contente pas de lister.** Une boucle de 3 éléments n'est pas un problème ; la même boucle sur une page appelée mille fois par minute en est un. Chaque verdict répond à une grille : fréquence, volume, contrainte, contexte, intention, balance gain/risque.
- **Il voit à travers les couches.** Un écran qui boucle sur une API, qui boucle elle-même sur la base : ce n'est pas deux petits défauts, c'est N × M requêtes. Il suit aussi les N+1 sans boucle visible : relations chargées à la demande, sérialiseurs appliqués à une liste, résolveurs GraphQL, messages envoyés d'un service à l'autre.
- **Il ne s'arrête pas au code.** La CI (GitHub Actions, GitLab CI, Azure Pipelines, Jenkins, CircleCI, Bitbucket) et les tests tournent à chaque modification : leur gaspillage se répète des centaines de fois par mois.
- **Il n'invente aucun chiffre.** Un gain est mesuré, ou exprimé simplement : « 121 requêtes → 9 ». Le score est calculé par un script, jamais à la main.
- **Il ne casse rien.** Lecture seule jusqu'à la correction ; instantanés avant/après des réponses de l'application ; une correction qui change le résultat est annulée, sauf si c'est un bug corrigé avec ton accord.

## Résultats mesurés

Trois projets open source peu maintenus, audités, corrigés, puis remesurés avec le même scénario de charge (k6, 1 CPU par service, même jeu de données avant et après) :

| Projet | Stack | CPU par requête (ou page vue) | Latence p95 | Accès en base, route la plus chargée | Tests |
|---|---|---|---|---|---|
| [Flask RealWorld](benchmarks/README.md#flask-realworld) | Python, Flask, SQLAlchemy, Postgres | 155,9 → **31,5 ms** (−80 %) | 747 → **41 ms** | 121 → **9** par liste d'articles | 31 → 33 verts (+2 tests de non-régression) |
| [Spring Boot RealWorld](benchmarks/README.md#spring-boot-realworld) | Java, Spring Boot, MyBatis, GraphQL | 63,9 → **22,8 ms** (−64 %) | 156 → **19 ms** | 391 → **43** par requête GraphQL | 68/68 verts avant et après |
| [Sock Shop](benchmarks/README.md#sock-shop) (9 dépôts) | Node.js, Go, Java, MySQL, MongoDB | 126,3 → **52,8 ms** par page vue (−58 %) | à 32 pages/s : 2 928 → **591 ms** | 43 → **14** opérations par ajout au panier ; 9 → **1** appel API par page vue | carts 24/24, catalogue 5/5, front-end 22 verts : identiques |

Ce qui a été corrigé, entre autres : un N+1 caché dans la sérialisation d'une liste, des requêtes à la fois lentes et fausses (produit cartésien), des jointures faites même quand leur filtre n'est pas demandé, 8 index manquants, un auteur rechargé élément par élément dans GraphQL, des logs SQL en DEBUG en production ; sur Sock Shop, un panier relu quatre fois par requête (dont par des arguments de logs `debug`), un appel au catalogue par article du panier sur chaque page, et un catalogue chargé en entier pour en afficher six produits.

Tout est rejouable : rapports d'audit, diffs, bancs Docker, mesures brutes et instantanés dans [benchmarks/](benchmarks/README.md) (vue graphique : `benchmarks/index.html`, à ouvrir dans un navigateur).

## Installation

Prérequis : [Claude Code](https://claude.com/claude-code), `python3` (3.9 ou plus récent), `git`. Optionnels : `gh` (historique des runs CI pour chiffrer les minutes gaspillées), Docker (mesure sous charge).

```bash
claude plugin marketplace add VirgileLas/GreenerTheStack
```

```bash
claude plugin install greenerthestack@greenerthestack
```

Puis ouvre une nouvelle session Claude Code. Depuis une session, les mêmes commandes existent sous la forme `/plugin marketplace add VirgileLas/GreenerTheStack` et `/plugin install greenerthestack@greenerthestack`.

Les scripts n'utilisent que la bibliothèque standard de Python : rien d'autre à installer.

## Utilisation

Il suffit de le demander :

- « Fais un audit green de ce projet »
- « Pourquoi ma CI est-elle si lente ? »
- « Réduis la consommation de la route `/api/articles` »
- « Y a-t-il des N+1 dans `orders/` ? »

Ou d'appeler le juge directement : `/greenerthestack:greenskill-analyser`.

**Deux modes.**
- **Analyser** (« audite », « analyse ») : jusqu'au rapport, puis il propose de corriger, en commençant par les actions prioritaires et les moins coûteuses.
- **Corriger** (« réduis », « optimise », « corrige ») : il applique les corrections locales une par une, avec tests, instantanés et mesure avant/après. Les corrections structurelles (un nouvel endpoint, un autre service) et celles de la CI sont proposées, pas appliquées sans ton accord.

**Portée.** Un extrait collé, un fichier, un dossier, un dépôt, ou un dossier qui contient plusieurs dépôts. Si ce n'est pas clair, il demande. Le score /100 n'est calculé qu'en portée projet.

**Ce que tu obtiens**, dans un dossier de travail séparé du code audité :
- `report.md` : le rapport, flux par flux, du plus fréquent au moins fréquent, avec pour chaque gaspillage la chaîne d'appels `fichier:ligne`, la correction avant/après et le gain attendu ;
- `summary.json` : le score global et par dépôt, les domaines notés, les actions classées par gain et par effort, les patterns communs à plusieurs dépôts ;
- `code/consolide.json` et `code/verdicts.json` : chaque constat et son verdict argumenté ;
- `db-connecteur.json` : l'inventaire des tables et collections atteintes, par qui, en lecture ou en écriture, en boucle ou non.

## Ce que contient le plugin

| Skill | Rôle |
|---|---|
| `greenskill-analyser` | **Le juge.** Orchestre l'audit, consolide les faits, rend les verdicts, pose les questions, calcule le score, écrit le rapport, corrige. |
| `greenskill-stack` | Couche 1 : mauvais usages propres à un langage (concaténation en boucle, recherche O(n²), regex ou client HTTP recréés, I/O non bufferisées, index manquants…). |
| `greenskill-flux` | Couches 2 et 3 : flux d'appels à travers les fichiers (entrée → boucle → appel → … → I/O), N+1 explicites et implicites, raccords front → API → base et producteur → file → consommateur entre services. |
| `green-ci` | Pipelines CI de tous les outils : cache, runs obsolètes non annulés, déclencheurs en double, matrices et crons disproportionnés, runners surdimensionnés, clones complets. Chiffré avec l'historique des runs quand il est disponible. |
| `green-test-node` | Suite de tests Node.js : infra relancée, base non optimisée, réseau réel, attentes fixes, E2E en excès. |
| `greenskill-connecteur` | Inventaire des accès en base, avec ce que chaque entité représente pour le métier. |

Les outils déterministes du juge, dans `greenerthestack/skills/greenskill-analyser/scripts/` :

| Script | Rôle |
|---|---|
| `scan.py` | Trouve les dépôts, leur profil (types de projet, CI, conteneurs) et leur hygiène (artefacts versionnés, gros fichiers, lockfiles). |
| `detect.py`, `flows.py`, `schema.py`, `pyast.py` | Candidats de la couche 1, chaînes de la couche 2, raccords de la couche 3, index et pagination lus dans le schéma et le SQL. Python lu par son arbre syntaxique. |
| `connecteur.py` | Inventaire des accès en base. |
| `score.py` | Score /100 par domaine, par dépôt et global ; actions classées. |
| `snapshots.py` | Instantanés JSON avant/après des réponses de l'application, et leur comparaison. |
| `mesure_charge.py` | Mesure sous charge : k6, CPU des conteneurs (cgroup), requêtes SQL et latence par route (Prometheus). |

## Ce qu'il sait voir

**Langages** : Python, Java, JavaScript/TypeScript, C#, Go. Pour les autres (PHP, Kotlin, Ruby, Rust), il applique les règles communes et le signale.

**Règles**, chacune documentée avec ce qu'il faut confirmer, pourquoi c'est un gaspillage, comment corriger, quand ne pas corriger et comment mesurer (`greenskill-analyser/references/`) :

| Fiche | Règles | Détectées par script |
|---|---|---|
| Communes (`commun.md`) | 19 : I/O réseau ou base en boucle, N+1 implicites, polling, logs en boucle, `SELECT *`, chargement complet en mémoire, requêtes non bornées, retries sans backoff, résolveurs GraphQL, index manquants, pagination sans ordre… | 14 |
| Python | 15 | 14 |
| Java | 13 | 12 |
| C# | 14 | 12 |
| JavaScript/TypeScript | 12 | 10 |
| Go | 10 | 7 |

Les règles non détectées par script se cherchent en lisant les chemins chauds : le juge les applique quand il lit les flux.

**Frameworks et ORM reconnus** : Express, NestJS, Fastify, Next, Flask, FastAPI, Django, Spring (MVC, Data, GraphQL), ASP.NET, gin, echo, chi, gorilla, go-kit ; SQLAlchemy (y compris Flask-SQLAlchemy), Django ORM, Peewee, JPA/Hibernate, MyBatis (mappers XML et annotations), Entity Framework, Mongoose, Sequelize, TypeORM, Prisma, database/sql, sqlx, GORM, mgo et mongo-driver ; sérialiseurs marshmallow et DRF ; RabbitMQ, Kafka, SQS, Celery.

**CI** : GitHub Actions, GitLab CI, Azure Pipelines, Jenkins, CircleCI, Bitbucket Pipelines.

## Méthode

- **Faits d'abord, jugement ensuite.** Les sous-skills établissent des faits sans rendre de verdict ; un seul juge tranche, sur une liste consolidée : un même N+1 vu par deux couches ne compte qu'une fois, et une seule réponse de l'utilisateur peut trancher plusieurs constats.
- **Pas de preuve, pas de constat.** Chaque fait cite `fichier:ligne`, une commande et son résultat, ou une absence constatée après une recherche nommée.
- **Interroger plutôt que supposer.** Une seule salve de 5 à 7 questions, avec le contexte, l'enjeu et une valeur par défaut pour chacune. Les réponses deviennent des hypothèses affichées en tête du rapport.
- **Le score suit les verdicts.** Un constat jugé Justifié ne fait pas baisser le score : voir [Le score /100](#le-score-100).
- **Corriger sans casser.** Instantanés et tests avant, diff minimal, tests et instantanés après, mesure dans les mêmes conditions. Les gains de natures différentes (code, puis index) sont mesurés séparément.
- **Mesurer honnêtement.** Comparaison sous le seuil de saturation de la version d'origine, puis capacité au débit cible ; méthode complète dans `references/mesure.md`.

## Le score /100

Le score dit, dépôt par dépôt, quelle part des bonnes pratiques vérifiables est respectée. Il est calculé par `score.py`, jamais à la main, et seulement en portée projet.

**1. Des checks notés 0, 1 ou 2.** Chaque règle vérifiée sur un dépôt devient un check : **2** conforme, **1** partiel, **0** absent ou violé. Un check sans objet (`NA`) ou non vérifiable (`NV`) ne compte pas. Chaque note s'appuie sur une preuve (`fichier:ligne`, commande et résultat).

**2. Regroupés par domaine.** Score d'un domaine = somme des notes ÷ (2 × nombre de checks) × 100.

| Domaine | Noté par | Ce qui fait baisser la note |
|---|---|---|
| `runtime` | les verdicts du juge sur le code | chaque règle des fiches des langages du dépôt est un check : 2 sans gaspillage confirmé, 1 pour un gaspillage, 0 s'il est sévère (N×M, impact élevé, ou atteint par un flux) |
| `ci` | `green-ci` | cache absent, runs obsolètes non annulés, déclencheurs en double, matrices et crons disproportionnés… |
| `tests` | `green-test-node` | infra relancée à chaque test, réseau réel, attentes fixes, E2E en excès… |
| `repo` | `scan.py` | artefacts versionnés, gros fichiers, lockfile absent, historique lourd |

**Le score suit les verdicts.** Un constat jugé **Justifié** (inhabituel mais nécessaire) repasse à 2 et ne pèse pas. Un constat **À mesurer** ne fait pas baisser la note du code ; en CI, tests ou hygiène, la note du spécialiste reste telle quelle (`NV` si lui-même n'a pas pu vérifier).

**3. Pondérés selon le type de projet.** Score du dépôt = moyenne des domaines notés, pondérée. Poids de base : `ci` 20, `runtime` 20, `tests` 15, `repo` 10. Le type du dépôt remonte ce qui compte pour lui : une API passe `runtime` à 25, un front passe `frontend` à 25, une bibliothèque `deps` à 25, un pipeline de données `data` à 25. Un domaine sans check noté sort du calcul.

**4. Puis global.** Score global = moyenne des dépôts. Niveaux : **85–100** Exemplaire · **70–84** Solide · **50–69** À consolider · **30–49** Fragile · **moins de 30** Critique.

**Exemple réel** : le service `catalogue` de Sock Shop (une API en Go), dans l'audit des 9 dépôts du projet (score global 85/100).

| Domaine | Score | Poids (API) |
|---|---|---|
| `ci` | 66 | 20 |
| `repo` | 67 | 10 |
| `runtime` | 95 | 25 |

(66 × 20 + 67 × 10 + 95 × 25) ÷ (20 + 10 + 25) = **79/100, Solide**. Docker et les tests Go n'ont pas encore de spécialiste : le rapport l'écrit « score partiel », juste sous le score.

**Les actions sont classées par ce qu'elles rapportent.** Chaque check en échec indique les points récupérés s'il passe à 2 : (2 − note) ÷ (2 × nombre de checks du domaine) × poids du domaine ÷ somme des poids × 100. Le classement se fait par priorité (P1 : gaspillage répété à chaque exécution), puis par gain divisé par l'effort (S = 1, M = 3, L = 8). Une règle en échec dans au moins deux dépôts est signalée comme **pattern systémique**, à corriger une seule fois (workflow réutilisable, image de base commune).

**Ce que le score n'est pas.** C'est un comptage de règles par domaine, pas un impact : un N+1 sur la route la plus appelée pèse autant qu'une regex recréée dans un cron mensuel. Le domaine `runtime` est souvent haut, parce que la plupart des règles passent : c'est le rapport, flux par flux, qui dit où est le gaspillage qui compte. Deux scores ne se comparent que sur les mêmes domaines notés, affichés à côté du score.

## Évaluation

La détection est évaluée à chaque version sur un corpus de dépôts dont les gaspillages ont été établis et corrigés à la main, avec mesure à l'appui. On mesure le rappel (part des vrais problèmes que les scripts trouvent), la précision (part des pistes proposées qui sont justes) et la couverture des entités en base. Un plancher par dépôt fait échouer l'évaluation en cas de régression.

| Dépôt | 1.0.0 | 1.2.0 |
|---|---|---|
| Flask RealWorld : rappel / précision | 0,56 / 1,0 | **0,67 / 0,95** (rappel 1,0 sur ce que les scripts sont censés voir) |
| Spring Boot RealWorld : rappel / précision | 0,17 / 0,33 | **0,43 / 0,90** |
| Entités en base retrouvées (les deux) | 1,0 et 0,57 | **1,0 et 1,0** |

Le reste du rappel correspond surtout à des problèmes que seule la lecture trouve aujourd'hui (jointures conditionnelles, produits cartésiens, cache absent, configuration de logs) : c'est le juge qui les établit en lisant les flux, pas les scripts. Les résolveurs GraphQL de Netflix DGS ne sont pas encore reconnus par les scripts.

## Limites

- **Fréquence supposée.** Le poids d'un flux vient des réponses de l'utilisateur ou d'hypothèses, pas encore de journaux d'accès ou de traces.
- **Score = comptage de règles par domaine**, pas un impact pondéré par la fréquence.
- **Résolution des appels par nom, sans types.** Approximative : chaque chaîne est relue par le skill avant d'être jugée. Python est lu par son arbre syntaxique, les autres langages par motifs.
- **Pas encore de spécialiste** pour Docker, le front (bundle, images), l'infrastructure as code, ni pour les tests hors Node.js : ces domaines sont signalés « non couverts » et le score est marqué partiel.
- **Couche 3** : les URL lues dans la configuration hors du code, les clients générés (OpenAPI, Feign, gRPC) et les routes montées par préfixe côté Express ne sont pas encore raccordés.
- **Mesures sur un seul poste.** Les valeurs absolues de CPU varient d'une série à l'autre quand la machine est chargée (sur Sock Shop, deux séries au même débit donnent −55 % et −58 %, avec 45 % d'écart sur les millisecondes) : seuls les rapports avant/après mesurés dans une même série sont publiés.
- **Pas de conversion en énergie ni en carbone** : les gains sont donnés en requêtes, en temps CPU et en latence, mesurés. À volume constant, l'énergie suit le temps CPU, mais le facteur dépend de la machine.
- **Descriptions des skills en français** : une demande en anglais peut ne pas déclencher le plugin ; l'appeler alors par son nom.
- **Le corpus d'évaluation est petit** (deux applications de démonstration de la même famille) : les chiffres ci-dessus ne garantissent pas la même précision sur tout projet.

## Développement

```
greenerthestack/
  .claude-plugin/plugin.json
  skills/
    greenskill-analyser/   SKILL.md (le juge), references/ (fiches de règles, contrat, mesure), scripts/, assets/bench/
    greenskill-stack/      greenskill-flux/   greenskill-connecteur/
    green-ci/              references/ par outil de CI, scripts/gh_stats.py
    green-test-node/
benchmarks/                rapports d'audit, diffs, bancs, mesures et instantanés des projets mesurés ; index.html
```

Tests des scripts (bibliothèque standard, quelques secondes) :

```bash
cd greenerthestack/skills/greenskill-analyser/scripts && python3 test_detect.py && python3 test_scripts.py
```

Le contrat entre le juge et les spécialistes (format des constats, domaines, priorités, calcul du score) est dans `greenskill-analyser/references/contract.md` : c'est le point de départ pour écrire un nouveau spécialiste.
