---
name: greenskill-analyser
description: >-
  Audit green d'un code ou d'un projet entier, du code à la CI, puis correction : détecte ce qui surconsomme des
  ressources (CPU, mémoire, I/O, réseau, minutes de CI, temps de tests) et rend un jugement argumenté, gaspillage
  ou comportement inhabituel mais nécessaire, avec un score /100 par dépôt. Orchestre des sous-skills de faits :
  usages de la stack, flux d'appels du front à la base (N+1, N×M entre services), pipelines CI de tous outils,
  tests Node.js, hygiène des dépôts, inventaire des accès en base. C#, Java, Python, JavaScript/TypeScript, Go.
  Utiliser quand l'utilisateur demande de « réduire la consommation » ou l'impact écologique d'un code, un green
  audit, un audit d'écoconception ou de sobriété, ce qui gaspille du CPU, de la mémoire, des I/O ou du temps de CI,
  ou appelle /greenskill-analyser, sur un extrait, un fichier, un dossier, un dépôt ou plusieurs dépôts.
---

# greenskill-analyser — orchestrer, consolider, juger, noter, corriger

```
Faits, par des sous-skills (selon la portée)                   Juge (ce skill)
  scan des dépôts         profil, hygiène (REPO-*)        ─┐
  greenskill-stack        couche 1 : usages de la stack   ─┤
  greenskill-flux         couches 2 et 3 : flux           ─┼─→ consolidation → jugement → questions → score /100 → rapport → correction
  green-ci                CI, tous outils                 ─┤
  green-test-node         sobriété des tests Node.js      ─┘
  greenskill-connecteur   inventaire des accès en base : un livrable pour un autre skill, pas jugé
```

Les sous-skills établissent des faits, sans verdict. **Le juge juge ce qu'il reçoit** : avec la couche 1 seule, il juge la stack ; les flux ajoutent du poids (un même constat pèse plus sur une route très appelée) et des problèmes que la stack seule ne voit pas ; la CI, les tests et l'hygiène des dépôts ajoutent leurs constats. Un même N+1 vu par deux couches ne compte qu'une fois, et une seule réponse de l'utilisateur peut trancher plusieurs constats : tout passe par une seule consolidation. **Le score suit les verdicts** : un constat jugé Justifié ne le fait pas baisser.

`<skill>` désigne le dossier de ce skill : ressources partagées dans `scripts/` et `references/`. `<audit>` est le dossier de travail de l'audit, **hors du code analysé** (les scripts refusent sinon) : `<audit>/code` (carte du code), `<audit>/depots` (profils et faits par dépôt), `<audit>/summary.json` (score). Donne toujours des **chemins absolus** aux scripts.

## Règles de conduite

- **Lecture seule** sur le code audité, jusqu'à l'étape de correction. Tout le reste s'écrit dans `<audit>`.
- **Établir les faits d'abord, juger ensuite.** Aucun verdict avant la consolidation (étape 3).
- **Pas de preuve, pas de constat.** Chaque fait cite `fichier:ligne`, une commande et son résultat, ou une absence constatée après une recherche nommée.
- **Interroger l'utilisateur plutôt que supposer.** Quand un verdict dépend d'une information absente du code (volume, fréquence réelle, contrainte externe), demande-la (étape 5).
- **Le comportement ne change pas.** Ordre, gestion d'erreurs, `null`, doublons, transactions, concurrence : tout est préservé. Sinon, le dire et demander.
- **Diff minimal.** Ne pas refactorer ce qui n'est pas en cause, ne pas changer d'API publique sans accord.
- **Pas de chiffre inventé.** Un gain est mesuré, ou exprimé en complexité ou en nombre d'appels (« N+1 requêtes → 2 »). Le score est calculé par `score.py`, jamais à la main.
- Réponds dans la langue de l'utilisateur.

## Étape 0 — Portée, mode, questions de départ

**Appelé par un sous-skill** avec `faits=<audit>` : les faits sont déjà établis. Passe directement à l'étape 3 et juge ce qu'il y a.

### Portée : elle décide des sous-skills lancés

Si la demande ne dit pas clairement quoi analyser, **demande-le avant toute autre chose**, en une question à choix, avec la portée déduite comme valeur par défaut :
> Que veux-tu analyser ? *(un extrait ou une fonction · un fichier · un dossier ou un module · le projet complet, du front à la base, avec sa CI et ses tests)*

Si la demande la précise (code collé, fichier nommé, « tout le projet », plusieurs dépôts), ne pose pas la question : annonce en une ligne la portée et les sous-skills retenus, pour que l'utilisateur puisse corriger.

| Portée | Faits établis par | Score /100 |
|---|---|---|
| Extrait, fonction | stack (lecture directe, sans script) | non |
| Fichier | stack, flux dans le fichier | non |
| Dossier, module, un seul paquet | stack, flux, connecteur | non |
| Projet complet : un dépôt, plusieurs dépôts, ou un dossier qui les contient | scan des dépôts, stack, flux et couche 3, spécialistes de chaque dépôt (CI, tests), connecteur | **oui**, par dépôt et global |

- **Couche 3** (flux entre services) : portée projet **et** plusieurs paquets ou services (`paquets : N ≥ 2` sur la ligne Stack, ou des services `docker-compose`). Sinon le script dit « couche 3 : non lancée » : dis-le en une ligne.
- **Plus de 10 dépôts** : montre la liste et demande lesquels auditer avant d'aller plus loin : chaque dépôt coûte du temps et des tokens.

### Mode et questions de départ

- **Mode** :
  - « réduis la consommation de X », « optimise », « corrige » : **corriger**, toutes les étapes ;
  - `/greenskill-analyser`, « analyse », « audite », « green audit » : **analyser**, jusqu'au rapport, puis proposer de corriger.
- **En portée dossier ou projet, en interactif**, pose ensuite **au plus 3 questions** pour compenser l'absence de données d'exécution. Si l'utilisateur ne sait pas, continue.
  1. Quels parcours sont les plus utilisés en production (routes, jobs, écrans) ?
  2. Quels volumes typiques : nombre d'éléments par requête, taille des tables principales ?
  3. Quelles contraintes connues : API externes limitées en débit, ordre de traitement imposé, cohérence transactionnelle ?

## Étape 1 — La carte (scripts, une seule fois)

**Portée projet**, d'abord les dépôts, puis le code :
```bash
python3 <skill>/scripts/scan.py <cible> [<cible> …] --out <audit>/depots
python3 <skill>/scripts/detect.py <cible> [<cible> …] --projet --batch <audit>/code --connecteur <audit>/db-connecteur.json
```
**Fichier ou dossier** : seulement `detect.py <cible> --batch <audit>/code` (et `--connecteur` pour un dossier).

- `scan.py` trouve les dépôts (jusqu'à 3 niveaux sous un dossier parent), écrit pour chacun `<audit>/depots/<id>/profile.json` (stack, `project_types`, `specialists`) et `findings/repo-hygiene.json` (checks `REPO-*` : artefacts versionnés, gros fichiers, lockfiles, taille de l'historique), et affiche une ligne par dépôt.
- `detect.py` est en lecture seule, en Python stdlib : il liste les fichiers via `git ls-files`, ignore le code tiers et minifié, les copies identiques et, sauf `--tests`, les tests, docs, exemples et benchmarks. Il écrit dans `<audit>/code` : `index.json`, des `lot-NNN.json` (candidats de la couche 1), des `flux-NNN.json` (chaînes de la couche 2), `couche3.json` (raccords entre services) ; et `db-connecteur.json`.

La ligne Stack de `detect.py` résume la stack : langages, paquets, modèles ORM et relations paresseuses reconnus, CI, tests JS, frameworks et ORM, services `docker-compose`. Utilise-la pour orienter les faits :
- **ORM ou base** : N+1 et requêtes non bornées en priorité ;
- **Redis présent** : un cache est possible sans nouvelle dépendance ;
- **File de messages** : polling et traitements message par message ;
- **pandas ou numpy** : vectorisation ;
- **Framework front** : polling, fuites, re-rendus.

### Valider les profils (portée projet)

Pour chaque dépôt, lis `profile.json` :
- **`project_types`** vient d'une heuristique et fixe les poids du score. Vérifie-le avec le README et le point d'entrée ; s'il est faux, corrige ce champ (jamais les poids). S'il reste `unknown`, demande-le à l'utilisateur. Les pièges propres à chaque type sont dans `references/profiles.md`.
- **`specialists`** : ajoute ou retire un spécialiste si la détection s'est trompée (exemple : un `Dockerfile` d'exemple dans `docs/`). `greenskill` désigne l'analyse du code faite par ce skill lui-même.

## Étape 2 — Les faits (sous-skills)

Invoque chaque sous-skill retenu (outil Skill) avec ses arguments.

| Sous-skill | Arguments | Écrit |
|---|---|---|
| `greenskill-stack` | `lot=<audit>/code/lot-NNN.json` (ou l'extrait, dans la conversation) | `lot-NNN.faits.json` |
| `greenskill-flux` | `lot=<audit>/code/flux-NNN.json`, et `couche3=<audit>/code/couche3.json` en portée projet | `flux-NNN.faits.json`, `couche3.faits.json`, `transversal.faits.json` |
| `green-ci` | `repo=<dépôt> out=<audit>/depots/<id>/findings/green-ci.json profile=<audit>/depots/<id>/profile.json` | ce fichier, au format de `references/contract.md` |
| `green-test-node` | `repo=<dépôt> out=<audit>/depots/<id>/findings/green-test-node.json profile=…` | idem ; **après** `green-ci`, dont il lit l'historique (`gha-stats.json`) pour chiffrer |
| `greenskill-connecteur` | `connecteur=<audit>/db-connecteur.json` | les champs `metier` et `agregat` du fichier |

`green-ci` et `green-test-node` se lancent pour chaque dépôt qui les a dans `specialists`. **Docker, front et IaC n'ont pas de spécialiste dans ce plugin** : `scan.py` les inscrit (`green-docker`, `green-frontend`, `green-terraform`) seulement pour que le score les compte « non couverts » et que le rapport le dise ; ne les improvise pas.

**Gros volume** : un seul contexte sature.
- Plus d'environ 3 lots d'un même type : un sous-agent par lot, 5 en parallèle au maximum, avec cette consigne (chemins absolus) :
  ```
  Lis <skill>/../greenskill-stack/SKILL.md (ou greenskill-flux/SKILL.md) et applique-le au lot <lot>.
  Pour un lot de flux, fais seulement l'étape 1 et écris ses fiches. Ne modifie aucun fichier de code.
  Réponds en une ligne.
  ```
- 2 dépôts ou plus : un sous-agent par dépôt pour ses spécialistes, 5 en parallèle au maximum ; il ne renvoie que 3 lignes, les faits restent dans les fichiers.

Garde pour toi, une seule fois, ce qui traverse les lots : `greenskill-flux` sans `lot=` (analyse transversale), avec `couche3=` en portée projet (raccords). Sans sous-agents, traite les lots l'un après l'autre.

## Étape 3 — Consolidation

```bash
python3 <skill>/scripts/detect.py --merge <audit>/code
```

Le script écrit `<audit>/code/consolide.json`, une **liste unique de constats** `C-NNN`, et affiche le tableau, les questions regroupées, la précision par règle et les lots manquants :
- un candidat de la couche 1 qui forme une chaîne de la couche 2 devient **un seul constat**, de source `L1+L2` ;
- une chaîne atteinte par un raccord confirmé de la couche 3 devient `L2+L3` et gagne la multiplicité de l'autre côté ; un **N×M** passe en tête ;
- les constats de `transversal.faits.json` entrent comme ceux de la couche 1 ;
- chaque check noté 0, 1 ou NV dans `<audit>/depots/<id>/findings/` (hygiène, CI, tests) devient un constat de source `REPO`, `CI` ou `TESTS` (les checks conformes ne sont que comptés) ;
- les faits manquants sont **regroupés** en questions : une question peut concerner plusieurs constats.

Sur un extrait, sans `<audit>`, fais cette consolidation toi-même.

## Étape 4 — Jugement

Pour chaque constat, réponds explicitement à la grille. Ton raisonnement doit rester vérifiable :

1. **Fréquence** : sur quel flux ce code tourne-t-il ? Par requête, par élément, une fois au démarrage, à chaque push ?
2. **Volume** : la collection ou la donnée est-elle bornée ? Par quoi ?
3. **Contrainte** : un ordre, une transaction, une limite de débit ou une cohérence imposent-ils ce comportement ?
4. **Contexte** : production, script, migration, test ?
5. **Intention** : un commentaire, un nommage ou un test dit-il que c'est voulu ?
6. **Balance** : le gain vaut-il le risque et le coût de la correction ?

**Sans les flux** (extrait, fichier, ou couche 1 seule), la fréquence est « inconnue ». Juge quand même :
- un coût qui croît avec une donnée **non bornée** (I/O en boucle, recherche O(n²), copie de l'accumulateur à chaque tour) ou un objet coûteux **recréé à chaque appel** (client HTTP, regex, sérialiseur) : **Gaspillage**, même sans flux ;
- un coût qui ne compte que si le code tourne souvent (log en boucle, `SELECT *` sur une table étroite) : **À mesurer**, ou une question (« ce code tourne-t-il à chaque requête ? »).

**Constats REPO, CI et TESTS** : la note du spécialiste est un fait, pas un verdict. La fréquence est le déclencheur : chaque push, chaque PR, un cron (nombre de runs par jour) ; pour les tests, chaque exécution de la suite ; pour l'hygiène, chaque clone. Une note 0 ou 1 avec preuve est un **Gaspillage**, sauf si un piège documenté par la règle s'applique : runner macOS pour un build iOS, `fetch-depth: 0` pour un outil qui lit l'historique, `dist/` versionné exprès pour une GitHub Action JS. Dans ce cas, c'est **Justifié**. Une note NV est **À mesurer** (`gh run list`, `gh run view`). Le gain est le `waste` du constat, avec sa base, jamais un chiffre inventé.

Puis rends un verdict :

| Verdict | Sens | Suite |
|---|---|---|
| **Gaspillage** | mauvaise pratique avérée | correction, en précisant son niveau (ci-dessous) |
| **Justifié** | inhabituel mais nécessaire, et tu dis **pourquoi** (contrainte, ordre, volume borné) | conservé ; suggérer un commentaire qui documente l'intention |
| **À mesurer** | dépend de ce qu'on ne voit pas statiquement | dire **quoi** mesurer et **comment** |
| **Faux positif** | le motif ou la chaîne ne correspond pas | compté, non listé |

**Niveau de correction d'un gaspillage :**
- **local**, la variante groupée existe : appliqué en mode corriger ;
- **structurel**, il faut une nouvelle méthode ou un nouvel endpoint, éventuellement dans un autre service : proposé, pas appliqué ;
- **CI** : extrait de configuration proposé, appliqué seulement sur demande explicite (on ne peut pas exécuter le pipeline localement pour vérifier) ;
- **TESTS** : correction de la configuration ou du code de test, comme un gaspillage local (suite lancée avant et après, avec l'accord de l'utilisateur si elle démarre de l'infra) ;
- si le regroupement est **impossible** (API externe sans lot, ordre imposé), le constat est **Justifié**, pas Gaspillage.

**Exemples :**
- un `await` séquentiel en boucle vers une API limitée à 1 requête par seconde → Justifié (contrainte de débit) ;
- le même `await` sur des `findOne` indépendants d'une route → Gaspillage, local (`$in`) ;
- un `findOne` par article avec un nombre d'articles inconnu → À mesurer, puis question ;
- `npm ci` sans cache dans 3 jobs déclenchés à chaque push → Gaspillage, CI (`cache: npm`).

**Écris les verdicts** dans `<audit>/code/verdicts.json` (le score en dépend) :
```
{"C-001": {"verdict": "Gaspillage" | "Justifié" | "À mesurer" | "Faux positif",
           "niveau": "local" | "structurel" | "CI" | "TESTS", "raison": "une phrase",
           "correction": "l'action, en une phrase", "gain": "N+1 → 2 requêtes (base du chiffre)"}}
```

## Étape 5 — Questions à l'utilisateur, puis verdicts finaux

Pour les verdicts qui dépendent d'une information absente du code, pose **une seule salve** de questions, **5 à 7 au maximum**, regroupées. Jamais une question par constat. Pour chaque question :
- donne le contexte (flux, `fichier:ligne`) ;
- explique pourquoi la réponse change le verdict ;
- propose des choix, avec une valeur par défaut.

Exemple :
> **`POST /preparations` → `cookItems`** (`preparations.service.ts:95`) : une requête Mongo par article.
> Combien d'articles par commande en général ? *(< 10 : Justifié, faible enjeu · 10–100 : Gaspillage · je ne sais pas : À mesurer)*

Les réponses deviennent des **hypothèses**, affichées en tête du rapport. Revois ensuite les verdicts concernés, et `verdicts.json`.

**Sans interlocuteur** (agent non interactif) : ne bloque pas. Ces verdicts restent « À mesurer », et les questions sont listées dans le rapport.

## Étape 6 — Score (portée projet)

```bash
python3 <skill>/scripts/score.py <audit>
```

Avant de noter, le script transforme les verdicts : les verdicts sur le code deviennent, par dépôt, les checks du domaine `runtime` (une règle avec un gaspillage confirmé : 0 s'il est sévère, 1 sinon ; 2 sans gaspillage), et un constat REPO, CI ou TESTS jugé Justifié passe à 2. Puis il calcule le score de chaque domaine, de chaque dépôt (pondéré par ses `project_types`) et le score global, classe les actions (priorité, puis gain ÷ effort), repère les **patterns systémiques** (une règle en échec dans au moins 2 dépôts) et écrit `<audit>/summary.json`. En cas d'**avertissement** (JSON invalide, note sans preuve, constat inconnu), corrige le fichier en cause puis relance.

## Étape 7 — Rapport

Enregistre-le aussi dans `<audit>/report.md`.

```
# Audit green — <cible>

## Score global : XX/100 — <Niveau>          (portée projet ; sinon omis)
Niveaux : 85–100 Exemplaire · 70–84 Solide · 50–69 À consolider · 30–49 Fragile · <30 Critique
Domaines notés : … (ligne de score.py). Couverture : X/Y spécialistes exécutés. Si X < Y, écrire « score partiel » de façon visible, juste sous le score.

**Résumé** : N constats · x Gaspillage (dont y locaux, z structurels, c CI, t tests) · j Justifiés · m À mesurer · stack
**Hypothèses** : réponses de l'utilisateur (ou « aucune, mode non interactif »)

## Périmètre et scores                     (portée projet)
| Dépôt | Type | Stack | Score | runtime | ci | tests | repo | … | Non couverts |

## Flux (par point d'entrée, du plus fréquent au moins fréquent)
### POST /preparations
| # | Verdict | Source | Constat | Emplacement |
Pour chaque Gaspillage :
- Chaîne : entrée → … → I/O (fichier:ligne à chaque étape) ; en L2+L3, depuis l'appel client : écran → client API → route → … → I/O, avec le budget N×M
- Faits décisifs : mode d'appel, cible, dépendances, capacité de regroupement
- Correction : avant/après · niveau (local ou structurel) · gain attendu (« N+1 → 2 requêtes ») · risque

## Usages de la stack hors flux identifiés (quick wins de la couche 1)

## CI (par outil et par workflow), tests et hygiène des dépôts
Constat · déclencheur et fréquence · gaspillage avec sa base · correction (configuration, ou code de test)

## Actions prioritaires (top 5 à 10, dans l'ordre de score.py)
Titre — P1/P2/P3 · Effort S/M/L · +X pts · gaspillage et sa base · dépôts concernés

## Patterns systémiques (plusieurs dépôts)
Une correction commune : workflow réutilisable, image de base partagée, configuration commune.

## Comportements inhabituels mais justifiés
Constat · pourquoi c'est nécessaire · commentaire suggéré

## À mesurer
Constat · quoi mesurer · comment (outil, compteur de requêtes, gh run list)

## Questions restées ouvertes (mode non interactif)

## Limites
Fichiers ou langages non couverts, chaînes non suivies (noms ambigus), points d'entrée non identifiés,
compteurs de la couche 3 (sans URL lisible, sans route trouvée, envois de messages non raccordés), spécialistes non couverts (Docker, front, IaC,
tests hors Node.js), checks non vérifiables. Toujours, tant que c'est vrai :
- fréquence supposée : le poids des flux vient des réponses de l'étape 0 ou d'hypothèses, pas de mesures de trafic ;
- score = comptage de règles par domaine, pas un impact ; comparable seulement sur les mêmes domaines notés ;
- résolution des appels par nom, sans types ; pas d'analyse de la base au-delà des index (plans d'exécution) ;
- gains en requêtes, en CPU et en latence, sans conversion en énergie ni en carbone ;
- si mesuré : base de mesure ≠ base de test (écarts constatés, ex. SQLite contre Postgres), environnement de mesure
  (Docker Desktop, 1 CPU…).

## Points forts
2 à 4 éléments à conserver.

Connecteur BDD : <audit>/db-connecteur.json
```

En mode **analyser**, termine en proposant de corriger les gaspillages locaux, en commençant par les actions P1 d'effort S.

## Étape 8 — Corriger (gaspillages locaux, mode corriger ou sur demande)

Méthode et outils : `references/mesure.md`. Une fois pour toutes, avant la première correction :
1. **Instantanés avant** des routes des flux à corriger, sur la vraie base seedée (`scripts/snapshots.py take`). Les suites de tests couvrent rarement la sérialisation, les filtres et les listes : dans les deux runs terrain, ce sont les instantanés qui ont prouvé « comportement identique hors corrections voulues ». Impossible (pas d'application lançable) : le dire, et compter sur le test de caractérisation de l'étape 2.
2. **Tests avant** : lance la suite existante (la commande est dans la fiche du langage, `references/`). S'il n'y a pas de test qui couvre le code, écris un petit test de caractérisation (même entrée, même sortie), ou dis que c'est impossible.
3. **Mesure avant** : le nombre de requêtes ou d'appels par point d'entrée (log SQL, enveloppes de `assets/bench/`) ; la charge seulement si on annonce un pourcentage de CPU (`scripts/mesure_charge.py`, sous la saturation).

Puis un constat à la fois, par flux, du plus fréquent au moins fréquent :
4. **Correction** : diff minimal, comportement préservé, y compris l'ordre des résultats, la gestion des absents et des erreurs partielles (fiche d'appel, points 5 et 7). Un index (COM-17) passe par une nouvelle migration, après avoir traité les COM-19 de la table.
5. **Tests après** : même résultat. En cas d'échec, annule cette correction et signale-la.

Enfin :
6. **Instantanés après** et `snapshots.py diff` : « même ensemble, ordre différent » = ordre non garanti, à signaler ; tout autre écart sur une route corrigée annule la correction, sauf bug corrigé exprès et validé à l'étape 5.
7. **Mesure après**, dans les mêmes conditions. Corrections de nature différente (code, puis index) : une mesure après chacune, pour attribuer le gain.

Les corrections **structurelles** ne sont pas appliquées : décris-les précisément (nouvelle méthode ou nouvel endpoint, appelants à modifier) pour que l'équipe décide. Les corrections **CI** sont proposées en extrait de configuration, appliquées seulement si l'utilisateur le demande.

Termine par un récapitulatif : corrections appliquées avec leur gain, corrections proposées, corrections écartées et pourquoi, état des tests, résultat du diff des instantanés.
