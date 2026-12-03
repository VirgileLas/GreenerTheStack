---
name: greenskill-analyser
description: >-
  Analyse green complète d'un code et de sa CI, puis correction : détecte ce qui surconsomme des ressources (CPU,
  mémoire, I/O, réseau, minutes de CI) et rend un jugement argumenté, gaspillage ou comportement inhabituel mais
  nécessaire. Orchestre des sous-skills de faits : usages de la stack (StringBuilder, HashSet, regex, clients
  recréés…), flux d'appels du front à la base (N+1 explicites et implicites, N×M entre services, services trop
  bavards), audit des pipelines CI, inventaire des accès en base. C#, Java, Python, JavaScript/TypeScript.
  Utiliser quand l'utilisateur demande de « réduire la consommation » ou l'impact écologique d'un code,
  d'optimiser sa sobriété ou son efficacité énergétique, de trouver ce qui gaspille du CPU, de la mémoire ou des
  I/O, ou appelle /greenskill-analyser, sur un extrait, une fonction, un fichier, un dossier ou un projet.
---

# greenskill-analyser — orchestrer, consolider, juger, corriger

```
Faits, par des sous-skills (selon la portée)                Juge (ce skill)
  greenskill-stack        couche 1 : usages de la stack    ─┐
  greenskill-flux         couches 2 et 3 : flux            ─┼─→ consolidation → jugement → questions → rapport → correction
  green-github-actions    audit de la CI                   ─┘
  greenskill-connecteur   inventaire des accès en base : un livrable pour un autre skill, pas jugé
```

Les sous-skills établissent des faits, sans verdict. **Le juge juge ce qu'il reçoit** : avec la couche 1 seule, il juge la stack ; les flux ajoutent du poids (un même constat pèse plus sur une route très appelée) et des problèmes que la stack seule ne voit pas ; la CI ajoute ses propres constats. Un même N+1 vu par deux couches ne compte qu'une fois, et une seule réponse de l'utilisateur peut trancher plusieurs constats : c'est pourquoi tout passe par une seule consolidation.

`<skill>` désigne le dossier de ce skill. Il contient les ressources partagées : `scripts/` et `references/`.

## Règles de conduite

- **Établir les faits d'abord, juger ensuite.** Aucun verdict avant la consolidation (étape 3).
- **Pas de preuve, pas de constat.** Chaque fait cite `fichier:ligne`.
- **Interroger l'utilisateur plutôt que supposer.** Quand un verdict dépend d'une information absente du code (volume, fréquence réelle, contrainte externe), demande-la (étape 5).
- **Le comportement ne change pas.** Ordre, gestion d'erreurs, `null`, doublons, transactions, concurrence : tout est préservé. Sinon, le dire et demander.
- **Diff minimal.** Ne pas refactorer ce qui n'est pas en cause, ne pas changer d'API publique sans accord.
- **Pas de chiffre inventé.** Un gain est mesuré, ou exprimé en complexité ou en nombre d'appels (« N+1 requêtes → 2 »).
- Réponds dans la langue de l'utilisateur.

## Étape 0 — Portée, mode, questions de départ

**Appelé par un sous-skill** avec `faits=<out>` : les faits sont déjà établis. Passe directement à l'étape 3 et juge ce qu'il y a.

### Portée : elle décide des sous-skills lancés

Si la demande ne dit pas clairement quoi analyser, **demande-le avant toute autre chose**, en une question à choix, avec la portée déduite comme valeur par défaut :
> Que veux-tu analyser ? *(un extrait ou une fonction · un fichier · un dossier ou un module · le projet complet, du front à la base)*

Si la demande la précise (code collé, fichier nommé, « tout le projet »), ne pose pas la question : annonce en une ligne la portée et les sous-skills retenus, pour que l'utilisateur puisse corriger.

| Portée | Faits établis par | Carte (étape 1) |
|---|---|---|
| Extrait, fonction | stack | aucune : lecture directe |
| Fichier | stack, flux dans le fichier | `detect.py <fichier> --batch <out>` |
| Dossier, module, un seul paquet | stack, flux, connecteur | `detect.py <dossier> --batch <out> --connecteur <out>/db-connecteur.json` |
| Projet complet | stack, flux et couche 3, CI, connecteur | `detect.py <racine> --projet --batch <out> --connecteur <out>/db-connecteur.json` |

- **Couche 3** (flux entre services) : portée projet **et** plusieurs paquets ou services (`paquets : N ≥ 2` sur la ligne Stack, ou des services `docker-compose`). Sinon le script dit « couche 3 : non lancée » : dis-le en une ligne.
- **CI** : portée projet **et** `CI : …` sur la ligne Stack. `github-actions` → `green-github-actions` (plugin green-audit). S'il n'est pas disponible dans la session, ou pour une autre CI (`gitlab-ci`, `azure-pipelines`, `jenkins`, `circleci`, `travis`, `bitbucket-pipelines`), ne l'improvise pas : la CI est « non couverte » dans les Limites du rapport.

### Mode et questions de départ

- **Mode** :
  - « réduis la consommation de X », « optimise », « corrige » : **corriger**, toutes les étapes ;
  - `/greenskill-analyser`, « analyse », « audite » : **analyser**, jusqu'au rapport, puis proposer de corriger.
- **En portée dossier ou projet, en interactif**, pose ensuite **au plus 3 questions** pour compenser l'absence de données d'exécution. Si l'utilisateur ne sait pas, continue.
  1. Quels parcours sont les plus utilisés en production (routes, jobs, écrans) ?
  2. Quels volumes typiques : nombre d'éléments par requête, taille des tables principales ?
  3. Quelles contraintes connues : API externes limitées en débit, ordre de traitement imposé, cohérence transactionnelle ?

## Étape 1 — La carte (script, une seule fois)

```bash
python3 <skill>/scripts/detect.py <cible> [--projet] --batch <out> [--connecteur <out>/db-connecteur.json] [--tests]
```

`<out>` est hors du code analysé (le script refuse sinon) ; `--batch auto` crée un dossier temporaire et l'affiche. Le script est en lecture seule, en Python stdlib : il liste les fichiers via `git ls-files`, ignore le code tiers et minifié, les copies identiques et, sauf `--tests`, les tests, docs, exemples et benchmarks. Il écrit dans `<out>` : `index.json`, des `lot-NNN.json` (candidats de la couche 1), des `flux-NNN.json` (chaînes de la couche 2), `couche3.json` (raccords entre services) et `db-connecteur.json`.

La première ligne résume la stack : langages, paquets, modèles ORM et relations paresseuses reconnus, CI, frameworks et ORM, services `docker-compose`. Utilise-la pour orienter les faits et pour décider de la couche 3 et de la CI :
- **ORM ou base** : N+1 et requêtes non bornées en priorité ;
- **Redis présent** : un cache est possible sans nouvelle dépendance ;
- **File de messages** : polling et traitements message par message ;
- **pandas ou numpy** : vectorisation ;
- **Framework front** : polling, fuites, re-rendus.

## Étape 2 — Les faits (sous-skills)

Invoque chaque sous-skill retenu (outil Skill) avec ses arguments ; il écrit ses faits dans `<out>`.

| Sous-skill | Arguments | Écrit |
|---|---|---|
| `greenskill-stack` | `lot=<out>/lot-NNN.json` (ou l'extrait, dans la conversation) | `lot-NNN.faits.json` |
| `greenskill-flux` | `lot=<out>/flux-NNN.json`, et `couche3=<out>/couche3.json` en portée projet | `flux-NNN.faits.json`, `couche3.faits.json`, `transversal.faits.json` |
| `green-github-actions` | `repo=<racine> out=<out>/ci/green-github-actions.json` | ce fichier, au format du contrat green-audit |
| `greenskill-connecteur` | `connecteur=<out>/db-connecteur.json` | les champs `metier` et `agregat` du fichier |

**Gros volume** (plus d'environ 3 lots d'un même type) : un seul contexte sature. Lance un sous-agent par lot, 5 en parallèle au maximum, avec cette consigne (chemins absolus) :
```
Lis <skill>/../greenskill-stack/SKILL.md (ou greenskill-flux/SKILL.md) et applique-le au lot <lot>.
Pour un lot de flux, fais seulement l'étape 1 et écris ses fiches. Ne modifie aucun fichier de code.
Réponds en une ligne.
```
Garde pour toi, une seule fois, ce qui traverse les lots : `greenskill-flux` sans `lot=` (étape 3, analyse transversale), avec `couche3=` en portée projet (étape 2, raccords). Sans sous-agents, traite les lots l'un après l'autre.

## Étape 3 — Consolidation

```bash
python3 <skill>/scripts/detect.py --merge <out>
```

Le script écrit `consolide.json`, une **liste unique de constats**, et affiche le tableau, les questions regroupées, la précision par règle et les lots manquants :
- un candidat de la couche 1 qui forme une chaîne de la couche 2 devient **un seul constat**, de source `L1+L2` ;
- une chaîne atteinte par un raccord confirmé de la couche 3 devient `L2+L3` et gagne la multiplicité de l'autre côté ; un **N×M** passe en tête ;
- les constats de `transversal.faits.json` entrent comme ceux de la couche 1 ;
- chaque check CI noté 0, 1 ou NV devient un constat de source `CI` (les checks conformes ne sont que comptés) ;
- les faits manquants sont **regroupés** en questions : une question peut concerner plusieurs constats.

Sur un extrait, sans `<out>`, fais cette consolidation toi-même.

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

**Constats CI** : la note du spécialiste est un fait, pas un verdict. La fréquence est le déclencheur (chaque push, chaque PR, un cron : nombre de runs par jour). Une note 0 ou 1 avec preuve est un **Gaspillage**, sauf si un piège documenté par la règle s'applique : runner macOS pour un build iOS, `fetch-depth: 0` pour un outil qui lit l'historique, pas d'annulation sur `main` pour un déploiement. Dans ce cas, c'est **Justifié**. Une note NV est **À mesurer** (`gh run list`, `gh run view`). Le gain est le `waste` du constat, avec sa base, jamais un chiffre inventé.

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
- **CI** : extrait YAML proposé, appliqué seulement sur demande explicite (on ne peut pas exécuter le pipeline localement pour vérifier) ;
- si le regroupement est **impossible** (API externe sans lot, ordre imposé), le constat est **Justifié**, pas Gaspillage.

**Exemples :**
- un `await` séquentiel en boucle vers une API limitée à 1 requête par seconde → Justifié (contrainte de débit) ;
- le même `await` sur des `findOne` indépendants d'une route → Gaspillage, local (`$in`) ;
- un `findOne` par article avec un nombre d'articles inconnu → À mesurer, puis question ;
- `npm ci` sans cache dans 3 jobs déclenchés à chaque push → Gaspillage, CI (`cache: npm`).

## Étape 5 — Questions à l'utilisateur, puis verdicts finaux

Pour les verdicts qui dépendent d'une information absente du code, pose **une seule salve** de questions, **5 à 7 au maximum**, regroupées. Jamais une question par constat. Pour chaque question :
- donne le contexte (flux, `fichier:ligne`) ;
- explique pourquoi la réponse change le verdict ;
- propose des choix, avec une valeur par défaut.

Exemple :
> **`POST /preparations` → `cookItems`** (`preparations.service.ts:95`) : une requête Mongo par article.
> Combien d'articles par commande en général ? *(< 10 : Justifié, faible enjeu · 10–100 : Gaspillage · je ne sais pas : À mesurer)*

Les réponses deviennent des **hypothèses**, affichées en tête du rapport. Revois ensuite les verdicts concernés.

**Sans interlocuteur** (agent non interactif) : ne bloque pas. Ces verdicts restent « À mesurer », et les questions sont listées dans le rapport.

## Étape 6 — Rapport

```
# Analyse green — <cible>

**Résumé** : N constats · x Gaspillage (dont y locaux, z structurels, c CI) · j Justifiés · m À mesurer · stack
**Couverture** : faits établis (stack, flux, couche 3, CI, connecteur) et ce qui n'a pas tourné, avec la raison
**Hypothèses** : réponses de l'utilisateur (ou « aucune, mode non interactif »)

## Flux (par point d'entrée, du plus fréquent au moins fréquent)
### POST /preparations
| # | Verdict | Source | Constat | Emplacement |
Pour chaque Gaspillage :
- Chaîne : entrée → … → I/O (fichier:ligne à chaque étape) ; en L2+L3, depuis l'appel client : écran → client API → route → … → I/O, avec le budget N×M
- Faits décisifs : mode d'appel, cible, dépendances, capacité de regroupement
- Correction : avant/après · niveau (local ou structurel) · gain attendu (« N+1 → 2 requêtes ») · risque

## Usages de la stack hors flux identifiés (quick wins de la couche 1)

## CI (par workflow)
Constat · déclencheur et fréquence · gaspillage avec sa base · correction YAML

## Comportements inhabituels mais justifiés
Constat · pourquoi c'est nécessaire · commentaire suggéré

## À mesurer
Constat · quoi mesurer · comment (outil, compteur de requêtes, gh run list)

## Questions restées ouvertes (mode non interactif)

## Limites
Fichiers ou langages non couverts, chaînes non suivies (noms ambigus), points d'entrée non identifiés,
compteurs de la couche 3 (sans URL littérale, sans route trouvée), CI non couverte.

Connecteur BDD : <out>/db-connecteur.json
```

En mode **analyser**, termine en proposant de corriger les gaspillages locaux.

## Étape 7 — Corriger (gaspillages locaux, mode corriger ou sur demande)

Un constat à la fois, par flux, du plus fréquent au moins fréquent :
1. **Tests avant** : lance la suite existante (la commande est dans la fiche du langage, `references/`). S'il n'y a pas de test qui couvre le code, écris un petit test de caractérisation (même entrée, même sortie), ou dis que c'est impossible.
2. **Correction** : diff minimal, comportement préservé, y compris l'ordre des résultats, la gestion des absents et des erreurs partielles (fiche d'appel, points 5 et 7).
3. **Tests après** : même résultat. En cas d'échec, annule cette correction et signale-la.
4. **Mesure** : de préférence le **nombre de requêtes ou d'appels par point d'entrée**, avant et après (log SQL, intercepteur). Sinon un micro-benchmark (`references/commun.md` et fiche du langage).

Les corrections **structurelles** ne sont pas appliquées : décris-les précisément (nouvelle méthode ou nouvel endpoint, appelants à modifier) pour que l'équipe décide. Les corrections **CI** sont proposées en extrait YAML, appliquées seulement si l'utilisateur le demande.

Termine par un récapitulatif : corrections appliquées avec leur gain, corrections proposées, corrections écartées et pourquoi, état des tests.
