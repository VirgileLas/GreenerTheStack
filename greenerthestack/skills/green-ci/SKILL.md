---
name: green-ci
description: >-
  Spécialiste green des pipelines CI, quel que soit l'outil (GitHub Actions, GitLab CI, Azure Pipelines, Jenkins,
  CircleCI, Bitbucket Pipelines) : repère les minutes CI gaspillées (pas de cache, runs obsolètes non annulés,
  déclencheurs en double, matrices et planifications disproportionnées, sondage du dépôt, runners macOS ou trop
  gros, jobs sans délai maximal, clones complets, builds Docker sans cache) et les chiffre avec l'historique des
  runs quand il est disponible. Utiliser quand greenskill-analyser l'appelle, ou quand
  l'utilisateur demande pourquoi sa CI est lente ou coûteuse, ou comment réduire ses minutes CI.
---

# Spécialiste CI — règles communes, syntaxe par outil

Ce skill suit le contrat des spécialistes (`<skill>/../greenskill-analyser/references/contract.md`) : format des constats, grille 0/1/2/NA/NV, priorités, preuves. Toutes les règles relèvent du domaine `ci`. `<skill>` désigne le dossier de ce skill.

Les règles sont **communes** à tous les outils (`references/commun-ci.md`, `CI-01` à `CI-12`) ; seule la syntaxe change, dans la fiche de l'outil. Ajouter un outil, c'est ajouter une fiche.

- **Appelé par greenskill-analyser** : tu reçois `repo= out=` et, en portée projet, `profile=`. Lis le contrat et, si un profil est fourni, les sections de ses `project_types` dans `<skill>/../greenskill-analyser/references/profiles.md`. Écris `out` et réponds en 3 lignes : tes notes deviennent des faits, que le juge transforme en verdicts.
- **Mode autonome**, sans `out` : audite le dossier courant et rends un rapport Markdown : score CI par outil (Σ notes / 2n × 100), constats classés, quick wins.

## Étape 1 — Outils et fiches

Repère les outils présents, puis lis `references/commun-ci.md` et la fiche de **chaque** outil trouvé :

| Fichier dans le dépôt | Outil | Fiche |
|---|---|---|
| `.github/workflows/*.yml` | GitHub Actions | `references/github-actions.md` |
| `.gitlab-ci.yml` | GitLab CI | `references/gitlab-ci.md` |
| `azure-pipelines.yml` | Azure Pipelines | `references/azure-pipelines.md` |
| `Jenkinsfile` | Jenkins | `references/jenkins.md` |
| `.circleci/config.yml` | CircleCI | `references/circleci.md` |
| `bitbucket-pipelines.yml` | Bitbucket Pipelines | `references/bitbucket-pipelines.md` |

Un autre outil (Travis, Drone, Buildkite…) : applique `commun-ci.md` avec la documentation de l'outil, et signale qu'il n'y a pas de fiche. Aucun pipeline → toutes les règles en `NA`, et terminé.

Lis **chaque** fichier de pipeline en entier, avec ce qu'il inclut (gabarits, workflows réutilisables, `include:`) : ce sont de petits fichiers. Note pour chaque job : déclencheurs, runner, matrice, étapes d'installation, délai maximal, conditions, dépendances entre jobs.

## Étape 2 — Mesure

- **GitHub Actions** :
  ```bash
  python3 <skill>/scripts/gh_stats.py <repo> --out <audit>/depots/<id>/gha-stats.json
  ```
  Le fichier va dans le dossier du dépôt, pas dans `findings/`, qui ne contient que des constats ; en mode autonome, dans un dossier temporaire. Lecture seule des 30 derniers jours via `gh` : par workflow, runs, événements, durée médiane, taux d'échec, relances, runs superposés non annulés, minutes-jobs du dernier run réussi et ses étapes les plus longues. Si la sortie dit `indisponible` (gh absent, non authentifié, pas de remote GitHub), continue sans.
- **Autres outils** : pas de script. Une CLI déjà authentifiée et en lecture seule peut servir (`glab ci list`, `az pipelines runs list`) ; sinon, pas d'historique.

Sans historique : les `waste` restent qualitatifs (`basis` seul) et CI-12 passe en `NV`. N'invente jamais de chiffre.

## Étape 3 — Règles

Pour chaque outil et chaque règle `CI-01` à `CI-12` de `commun-ci.md` : vérifie avec la ligne de la fiche de l'outil, note, cite la preuve (`fichier:ligne`), et chiffre le gaspillage avec l'historique s'il existe (formules dans `commun-ci.md` et la fiche). Les comportements réglés **hors dépôt** (annulation automatique, planifications, rétention dans l'interface) : `NV`, preuve « réglage hors dépôt : <lequel> », et une question dans `finding`.

Avec plusieurs outils dans un même dépôt, note chaque règle par outil (`"rule": "CI-02"`, et l'outil dans `finding`).

## Étape 4 — Sortie

- **Appelé par greenskill-analyser** : écris `out` au format du contrat, avec `"skill": "green-ci"`, `"version": "0.2.0"` et les 12 checks par outil, y compris les notes 2 avec leur preuve. Dans `finding`, nomme l'outil et le pipeline ou le workflow ; dans `fix`, donne l'extrait prêt à coller, dans la syntaxe de l'outil.
- **Autonome** : rapport Markdown dans la langue de l'utilisateur : score CI par outil, actions classées (priorité, puis gain ÷ effort), quick wins et, si l'historique existe, le total de minutes-jobs par mois.
