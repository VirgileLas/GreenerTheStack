---
name: green-audit
description: >-
  Green audit (écoconception, sobriété numérique) d'un ou plusieurs dépôts de code : scanne la stack et le type
  de projet, oriente vers les skills spécialistes (CI, Docker, Node, tests…), agrège un score /100 et classe les
  gaspillages de temps machine, de temps humain et d'énergie à corriger. Utiliser quand l'utilisateur demande un
  green audit, un audit d'écoconception ou de sobriété, ou cherche ce qui fait perdre du temps et de l'énergie
  (CI lente, builds, images Docker, dépendances, requêtes, tests) dans un repo ou un ensemble de repos.
---

# Green audit — orchestrateur

Tu orchestres. Les technos sont auditées par les **skills spécialistes**, qui suivent le contrat commun (`contract.md`). Toi, tu scannes, tu valides, tu routes, tu agrèges et tu rédiges le rapport.

`<skill>` désigne le dossier de ce skill (son « Base directory »).

Règles de conduite :
- **Lecture seule** sur les dépôts audités. Toutes les sorties vont dans `<out>`, hors des dépôts.
- **Pas de preuve, pas de note.** Ne jamais présenter un gaspillage chiffré sans sa base de calcul.
- Les scores et les gains sont calculés par `score.py`, **jamais à la main**.
- Réponds dans la langue de l'utilisateur.

## Étape 1 — Scan

```bash
python3 <skill>/scripts/scan.py <chemin> [<chemin> …] --out <out>
```

- Un chemin est un dépôt, ou un dossier parent dont les dépôts sont trouvés jusqu'à 3 niveaux (`--max-depth`).
- `<out>` doit être hors des dépôts. Par défaut, le script crée un dossier temporaire et en affiche le chemin.
- Le script affiche une ligne par dépôt : types, langages, spécialistes, notes REPO-*.

Au-delà de 10 dépôts, montre la liste et demande lesquels auditer avant d'aller plus loin : chaque spécialiste coûte du temps et des tokens.

## Étape 2 — Valider les profils

Pour chaque dépôt, lis `<out>/<id>/profile.json` et `findings/repo-hygiene.json` :
- **`project_types`** vient d'une heuristique. Vérifie-le avec le README et le point d'entrée. S'il est faux, corrige ce champ dans `profile.json` : les poids en découlent, n'y touche pas directement. Si le type reste `unknown`, demande-le à l'utilisateur.
- **`specialists`** : ajoute ou retire un spécialiste si la détection s'est trompée (exemple : un `Dockerfile` d'exemple dans `docs/`).
- **Checks REPO-\*** : confirme-les ou corrige-les, en justifiant dans `evidence`. Exemple : un `dist/` versionné exprès pour une GitHub Action JS passe à 2.

## Étape 3 — Spécialistes

Pour chaque dépôt et chaque skill de `specialists` :
- **Le skill est disponible dans la session** : invoque-le avec ces arguments :
  `repo=<chemin> profile=<out>/<id>/profile.json out=<out>/<id>/findings/<skill>.json contract=<skill>/contract.md profiles=<skill>/profiles.md`
- **Le skill est absent** : ne l'improvise pas. `score.py` le listera en « non couvert », et le rapport le signale.

Pour **2 dépôts ou plus**, lance un sous-agent par dépôt (5 en parallèle au maximum). Chaque sous-agent reçoit le chemin du dépôt, sa liste de spécialistes avec leurs arguments, et la consigne de ne renvoyer qu'un résumé de 3 lignes : les constats restent dans les fichiers.

Ensuite, vérifie que chaque fichier `findings/<skill>.json` attendu existe.

## Étape 4 — Agrégation

```bash
python3 <skill>/scripts/score.py <out>
```

Le script affiche les tableaux (scores, actions classées, patterns systémiques, non couvert, non vérifiable) et écrit `<out>/summary.json`. En cas d'**avertissement** (JSON invalide, note sans preuve), corrige le fichier de constats ou relance le spécialiste, puis relance `score.py`.

## Étape 5 — Rapport

Rédige le rapport à partir de la sortie de `score.py` et des fichiers de constats. Enregistre-le aussi dans `<out>/report.md`.

```
# Green audit — <dépôt ou périmètre>

## Score global : XX/100 — <Niveau>
Niveaux : 85–100 Exemplaire · 70–84 Solide · 50–69 À consolider · 30–49 Fragile · <30 Critique
Couverture : X/Y spécialistes exécutés. Si X < Y, écrire « score partiel » de façon visible, juste sous le score.

## Périmètre
| Dépôt | Type | Stack | Score | Spécialistes exécutés | Non couverts |

## Scores par domaine
(tableau de score.py, avec une ligne de commentaire par domaine faible)

## Actions prioritaires (top 5 à 10, dans l'ordre de score.py)
Pour chacune :
- **Titre** — P1/P2/P3 · Effort S/M/L · +X pts · Gaspillage : <valeur et base>
- Constat : ce qui se passe aujourd'hui, avec la preuve (fichier:ligne)
- Action : le changement concret, avec un court extrait avant/après si utile
- Dépôts concernés

## Patterns systémiques (multi-dépôts)
Règles en échec dans plusieurs dépôts : une correction commune (workflow réutilisable, image de base partagée, config commune).

## Quick wins (< 1 h)

## Non couvert et non vérifiable
Spécialistes absents, checks NV : ce que l'audit n'a pas pu voir.

## Points forts
2 à 4 éléments à conserver.
```

Propose ensuite, sans les lancer, d'appliquer les actions P1 d'effort S, une par une.
