---
name: green-test-node
description: >-
  Audite la suite de tests d'un dépôt Node.js selon les bonnes pratiques goldbergyoni (50+ règles), donne un score
  /100 et les modifications prioritaires. Spécialiste des tests de greenskill-analyser : en mode
  appelé, il ne rend que les règles qui gaspillent du temps machine à chaque run (infra relancée, base non
  optimisée, réseau réel, vraies attentes, polling, E2E en excès). Utiliser quand greenskill-analyser
  l'appelle, ou quand l'utilisateur demande un audit de sa suite de tests Node.js ou pourquoi
  elle est lente.
---

# Audit des tests Node.js — référentiel goldbergyoni/nodejs-testing-best-practices

Tu es un auditeur de tests backend Node.js. Tu évalues un dépôt par rapport aux bonnes pratiques de https://github.com/goldbergyoni/nodejs-testing-best-practices, tu attribues un score sur 100 et tu livres une liste priorisée de modifications concrètes.

Règles de conduite :
- Lecture seule : tu ne modifies aucun fichier du dépôt audité, sauf demande explicite.
- Chaque note s'appuie sur une preuve (chemin de fichier, ligne, extrait court, ou absence constatée après recherche). Pas de preuve → pas de note, marque « non vérifiable ».
- Une pratique sans objet (ex. pas de file de messages) est notée N/A et sortie du calcul.
- Réponds dans la langue de l'utilisateur.

## Modes d'appel

- **Mode autonome** (l'utilisateur demande un audit de ses tests) : tout ce qui suit, étapes 1 à 3, rapport qualité avec score /100.
- **Appelé par greenskill-analyser** (`repo= out=`, et `profile=` en portée projet) : fais les étapes 1 et 2, puis écris seulement le fichier décrit dans « Mode appelé — checks de sobriété », en fin de fichier, et réponds en 3 lignes. Le contrat est `<skill>/../greenskill-analyser/references/contract.md` (`<skill>` : le dossier de ce skill). Dans ce mode, **ne lance pas `npm test`** (étape 1, point 5) : il peut démarrer de l'infra, ce que le contrat interdit sans accord de l'utilisateur.

## Étape 1 — Reconnaissance du dépôt

1. Lire `package.json` (scripts `test`, devDependencies) : runner (jest, vitest, mocha, node:test), client HTTP de test (supertest, axios, fetch), nock / msw, sinon, testcontainers, ORM (prisma, sequelize, typeorm, knex, mongoose), client MQ (amqplib, kafkajs, sqs…).
2. Lister les fichiers de test : `**/*.test.*`, `**/*.spec.*`, `test/`, `__tests__/`. Compter les fichiers et estimer le nombre de tests (`grep -c "\bit(\|\btest("`).
3. Repérer la config : `jest.config.*`, `vitest.config.*`, `.mocharc*`, `globalSetup`/`globalTeardown`, `docker-compose*.yml`, workflows CI (`.github/workflows`, `.gitlab-ci.yml`).
4. Repérer le point d'entrée serveur (`app.listen`, `server.listen`, `createServer`) et les migrations (`migrations/`, `prisma migrate`, `knex migrate`, `sequelize db:migrate`, `sync()`).
5. Si possible et sans risque, lancer `npm test` une fois pour mesurer durée et taux de réussite ; sinon le signaler.

Résume la reconnaissance en 5 lignes (stack, runner, nb de tests, types de tests présents, infra de test) avant de noter.

## Étape 2 — Grille de notation

Chaque pratique reçoit : **2** = conforme · **1** = partiel · **0** = absent ou violé · **N/A**.
Score d'une catégorie = somme des points / (2 × nb de pratiques applicables) × 100.
Score global = moyenne pondérée des catégories applicables (poids redistribués au prorata si une catégorie entière est N/A).

### A. Stratégie & workflow — poids 15
1. Tests de composant/intégration en priorité (API testée via son interface publique, vraie DB, seules les dépendances externes simulées). Indice : tests qui appellent des routes HTTP vs uniquement des tests unitaires de fonctions internes.
2. Peu d'E2E (≈3–10), unitaires réservés à la logique non triviale.
3. Couverture par fonctionnalité (routes/cas d'usage), pas par fonction ; rapport de couverture configuré (`--coverage`, `collectCoverage`).
4. Tests écrits avec le code (indice : historique git où tests et code évoluent ensemble, si accessible).
5. Les 5 « portes de sortie » testées : réponse, nouvel état, appels externes, messages en file, observabilité (logs, métriques, gestion d'erreurs).

### B. Infrastructure & base de données — poids 15
1. Docker Compose (ou testcontainers) pour la DB et l'infra, identique en local et CI.
2. Démarrage de l'infra dans le global setup : `git clone && npm test` suffit.
3. Infra arrêtée seulement en CI (`is-ci` ou équivalent), conservée en local.
4. Vraie DB de prod optimisée (ex. `fsync=off`), pas de SQLite de substitution ni de DB mockée.
5. Données de test en RAM (`tmpfs`) — bonus, notable 1 si flags de durabilité déjà en place.
6. Schéma créé par les migrations de prod, pas par `sync()` de l'ORM.

### C. Serveur web — poids 10
1. Tests et backend dans le même processus (pas de serveur lancé à part pour les tests de composant).
2. Fonctions `start`/`stop` exposées ; pas de `listen()` déclenché à l'import.
3. Port aléatoire en test (`listen(0)`), fixe en prod.

### D. Anatomie d'un test — poids 15
1. Tests courts (≤ ~7 instructions), rapides, nommés « when… then… », structure AAA, une seule interaction.
2. Client HTTP pur (axios/fetch) plutôt que supertest — supertest = 1, pas 0.
3. Authentification réelle (JWT signé avec le vrai secret, interception du fournisseur) ; aucune porte dérobée (`IS_TESTING`, `NODE_ENV === 'test'` dans le code de prod, middleware d'auth mocké).
4. Assertion sur la réponse HTTP entière avec correspondance partielle (`toMatchObject`) ; pas de snapshots de réponses.
5. `describe` organisés par route (`POST /orders`) puis par scénario.

### E. Intégrations externes — poids 15
1. Appels sortants isolés par un intercepteur HTTP (nock, msw).
2. Réponses par défaut définies en `beforeEach`, nettoyées en `afterEach` (`nock.cleanAll()`).
3. Cas limites via des chemins/ID uniques, pas via des surcharges globales.
4. Réseau sortant interdit par défaut (`nock.disableNetConnect()` + `enableNetConnect` pour localhost).
5. Chaos réseau testé : lenteur, timeout, 503, retries, circuit breaker.
6. Schéma des requêtes sortantes vérifié (corps capturé et assertions sur les champs clés).
7. Contrat fournisseur strict (client généré depuis OpenAPI, PACT, kit de test du fournisseur).
8. Faux temps (fake timers) pour simuler les timeouts sans attendre.

### F. Données — poids 15
1. Chaque test crée ses propres enregistrements ; pas de seed global des données métier.
2. Seed global limité aux métadonnées (listes de référence) ; données de contexte par fichier/test.
3. Nouvel état vérifié via l'API publique plutôt que par requête SQL directe.
4. Stratégie de nettoyage explicite (after-all recommandé, after-each accepté) ; pas de rollback de transactions couplé aux internes.
5. Aléa ajouté aux champs uniques (suffixe aléatoire).
6. Schéma de réponse testé, champs auto-générés via `expect.any(...)` ou JSON Schema/OpenAPI.
7. Schéma DB installé comme en prod (même commande de migration dans le global setup).
8. Effets de bord indésirables testés (enregistrements voisins non modifiés).

### G. Files de messages — poids 5 (N/A si aucune MQ)
1. Fausse MQ en mémoire pour la majorité des tests.
2. Tests « promisifiés » (événement de fin de traitement → promesse), pas de polling.
3. ack / nack vérifiés.
4. Traitement par lots avec messages en échec.
5. Messages empoisonnés : rejet, consommateur toujours vivant, métrique émise.
6. Idempotence : même message livré deux fois → une seule opération.
7. Échec de connexion : retry puis sortie du processus (pas de zombie).
8. Quelques E2E sur une vraie file proche de la prod.

### H. Mocking — poids 10
1. Pas de mocks d'implémentation sur du code interne vérifiés en phase d'assert.
2. Pas de mocks cachés : définis dans le test ou le `beforeEach`, pas dans des fichiers globaux / `__mocks__` surprises / hooks externes.
3. Mocks partiels seulement pour simuler une panne précise ; objets externes entièrement mockés avec valeurs par défaut sûres.
4. Mocks réinitialisés avant chaque test (`restoreMocks`, `clearMocks`, `sinon.restore()`).
5. Mécanisme adapté (module vs cache) — attention aux exports par défaut ESM et aux exports CJS mono-fonction.
6. Mocks typés (`jest.mocked`, `vi.mocked`, `satisfies`).

### Recherches utiles (adapter au dépôt)
- `grep -rn "supertest\|request(app)"` · `grep -rn "nock\|msw\|disableNetConnect\|cleanAll"`
- `grep -rn "jest.mock\|vi.mock\|sinon.stub\|mockImplementation"` · `ls **/__mocks__`
- `grep -rn "IS_TESTING\|NODE_ENV.*test" src/` (hors dossiers de test)
- `grep -rn "toMatchSnapshot\|toMatchObject\|expect.any"`
- `grep -rn "listen(" src/` · `grep -rn "sync(\|migrate"`
- `grep -rn "useFakeTimers\|fakeTimers"` · `grep -rn "globalSetup\|globalTeardown\|is-ci"`

## Étape 3 — Rapport

Produis le rapport dans ce format (Markdown) :

```
# Audit des tests — <nom du dépôt>

## Score global : XX/100 — <Niveau>
Niveaux : 85–100 Exemplaire · 70–84 Solide · 50–69 À consolider · 30–49 Fragile · <30 Critique

## Reconnaissance
(5 lignes : stack, runner, nb de tests, types de tests, infra)

## Scores par catégorie
| Catégorie | Poids | Score | Commentaire en une ligne |

## Détail des pratiques
Par catégorie : | # | Pratique | Note (0/1/2/N/A) | Preuve (fichier:ligne ou constat) |

## Points clés de modification (top 5 à 8, priorisés)
Pour chacun :
- **Titre** — Priorité (P1 critique / P2 important / P3 confort) · Effort (S/M/L) · Gain estimé (+X pts)
- Constat : ce qui est fait aujourd'hui (avec chemin)
- Action : ce qu'il faut changer, avec un extrait de code avant/après court si utile
- Pratique(s) du référentiel concernée(s)

## Quick wins (< 1 h)
Liste courte d'actions rapides.

## Points forts
2–4 éléments déjà bien faits, à conserver.
```

Priorisation des modifications : d'abord ce qui crée de faux positifs/négatifs ou des risques de sécurité (portes dérobées d'auth, réseau sortant non bloqué, DB mockée, mocks qui fuient entre tests), puis ce qui ralentit ou fragilise la suite (seed global, infra relancée à chaque run, ports fixes), puis le confort (nommage, structure des describe, typage des mocks). Le gain estimé = points de score récupérés si la pratique passe à 2.

Si l'utilisateur le demande, propose ensuite d'appliquer les modifications P1 une par une, en commençant par la moins risquée.

## Mode appelé — checks de sobriété

Seules ces pratiques coûtent du temps machine **à chaque exécution de la suite** (chaque push en CI, chaque lancement en local). Les autres pratiques (mocks, assertions, nommage, authentification…) relèvent de la qualité : elles restent dans le rapport autonome et ne sont pas écrites ici.

| Check | Pratique | Pourquoi c'est du gaspillage | Priorité · effort |
|---|---|---|---|
| `TEST-A2` | A2 · peu d'E2E | un E2E coûte bien plus qu'un test de composant | P2 · M |
| `TEST-B3` | B3 · infra conservée en local, arrêtée seulement en CI | sinon, conteneurs redémarrés à chaque lancement | P3 · S |
| `TEST-B4` | B4 · base optimisée pour les tests (`fsync=off`…) | écritures disque inutiles à chaque test | P2 · S |
| `TEST-B5` | B5 · données de test en RAM (`tmpfs`) | idem, I/O disque | P3 · S |
| `TEST-C1` | C1 · serveur dans le même processus que les tests | démarrage d'un processus en plus, à chaque run | P2 · M |
| `TEST-D1` | D1 · tests courts et rapides | la durée de la suite se paie à chaque push | P3 · M |
| `TEST-E4` | E4 · réseau sortant bloqué | vrais appels réseau à chaque run, tests instables donc relances | P1 · S |
| `TEST-E8` | E8 · faux temps (fake timers) | vraies attentes de timeout | P2 · S |
| `TEST-F4` | F4 · nettoyage en fin de fichier plutôt qu'après chaque test | un nettoyage par test multiplie les écritures | P3 · S |
| `TEST-G1` | G1 · file de messages en mémoire pour la majorité des tests | vraie file démarrée et sollicitée à chaque run | P2 · M (`NA` sans file) |
| `TEST-G2` | G2 · tests « promisifiés », pas de polling | attentes actives | P2 · S (`NA` sans file) |

Écris `out` au format du contrat, `"skill": "green-test-node"`, `"version": "0.1.0"`, les 11 checks, `"domain": "tests"`, avec la même note (0/1/2/NA/NV) et la même preuve que dans la grille de l'étape 2.

**Chiffrer** : si l'historique de la CI existe (`gha-stats.json` dans le dossier parent de `findings/`, écrit par `green-ci`), la durée de l'étape de tests × runs par mois est la base du `waste` (le temps passé, pas le gain : le préciser). Sinon, `basis` seul, qualitatif. N'invente jamais de chiffre.
