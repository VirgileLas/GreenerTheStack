---
name: green-github-actions
description: >-
  Spécialiste green-audit des workflows GitHub Actions : repère les minutes CI gaspillées (pas de cache, runs
  obsolètes non annulés, déclencheurs en double, matrices et crons disproportionnés, runners macOS inutiles,
  jobs sans timeout, builds Docker sans cache) et les chiffre avec l'historique gh quand il est disponible.
  Utiliser quand green-audit l'appelle, ou quand l'utilisateur demande pourquoi sa CI GitHub Actions est lente
  ou coûteuse, ou comment réduire ses minutes CI.
---

# Spécialiste GitHub Actions — règles GHA

Ce skill suit le contrat green-audit (`contract.md`) : format des constats, grille 0/1/2/NA/NV, priorités, preuves. Toutes les règles relèvent du domaine `ci`.

- **Mode orchestré** : tu reçois `repo= profile= out= contract= profiles=`. Lis `contract.md`, puis, dans `profiles.md`, les sections des `project_types` du profil. Écris le fichier `out` et réponds en 3 lignes.
- **Appelé par greenskill-analyser** : tu reçois `repo= out=` seulement. Le contrat est dans `<skill>/../green-audit/contract.md` ; sans profil, ne lis pas `profiles.md`. Écris le fichier `out` comme en mode orchestré et réponds en 3 lignes : tes notes deviennent des faits, que le juge de greenskill-analyser transforme en verdicts.
- **Mode autonome**, sans `out` : audite le dossier courant. Le contrat est dans `../green-audit/contract.md`. Rends un rapport Markdown : score CI (Σ notes / 2n × 100), constats classés, quick wins.

`<skill>` désigne le dossier de ce skill.

## Étape 1 — Inventaire

```bash
git -C <repo> ls-files .github/workflows .github/actions .github/dependabot.yml renovate.json .github/renovate.json
```

Lis **chaque** workflow en entier : ce sont de petits fichiers. Suis les workflows réutilisables (`uses: ./.github/workflows/…`) et les actions composites locales. Note pour chaque job : déclencheurs, `runs-on`, matrice, étapes d'installation, `timeout-minutes`, `if:`, `needs:`.

Aucun workflow → toutes les règles en NA, et terminé.

## Étape 2 — Mesure

```bash
python3 <skill>/scripts/gh_stats.py <repo> --out <dossier de out>/gha-stats.json
```

Cette commande lit en lecture seule les 30 derniers jours via `gh`. Elle donne, par workflow : runs, événements, durée médiane, taux d'échec, relances, runs superposés non annulés, et minutes-jobs mesurées sur le dernier run réussi, avec ses étapes les plus longues.

Si la sortie dit `indisponible` (gh absent, non authentifié, pas de remote GitHub), continue sans : les `waste` restent qualitatifs (`basis` seul) et GHA-12 passe en NV. N'invente jamais de chiffre.

## Étape 3 — Règles

Pour chaque règle : vérifie, note, cite la preuve (`fichier:ligne`) et chiffre le gaspillage avec les stats si elles existent. Les quantifications indiquées sont des formules : écris toujours la base dans `waste.basis`.

### GHA-01 — Annuler les runs obsolètes · P1 · S
- **2** : chaque workflow déclenché par `push` ou `pull_request` a un `concurrency` avec `cancel-in-progress`. **1** : seulement certains. **0** : aucun.
- **Piège** : sur `main`, annuler un déploiement en cours est dangereux. Il faut conditionner.
- **Correction** :
  ```yaml
  concurrency:
    group: ${{ github.workflow }}-${{ github.ref }}
    cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}
  ```
- **Quantification** : `superseded_not_cancelled` × `median_wall_min` × nombre de jobs.

### GHA-02 — Cache des dépendances · P1 · S
- **2** : chaque job qui installe des dépendances a un cache. Exemples : `setup-node` avec `cache: npm|yarn|pnpm`, `setup-python` avec `cache: pip|poetry|pipenv`, `setup-java` avec `cache: maven|gradle`, `setup-go` en v4+ (cache actif par défaut), ou `actions/cache` avec une clé basée sur le hash du lockfile. **1** : une partie des jobs. **0** : aucun.
- **Pièges** : mettre `node_modules` en cache avec `npm ci` ne sert à rien, car `npm ci` supprime `node_modules`. Il faut cacher `~/.npm`, ce que fait `cache: npm`. Une clé de cache sans hash du lockfile sert un cache périmé ou n'est jamais réutilisée.
- **Quantification** : durée de l'étape d'installation dans `jobs[].steps` × runs/mois × jobs concernés. C'est le temps passé, pas le gain : le préciser.

### GHA-03 — Déclencheurs ciblés · P1 · S
- **2** : pas de double déclenchement, filtres `paths` ou `paths-ignore` là où c'est utile (docs, monorepo), PR en brouillon ignorées pour les jobs lourds. **1** : un seul de ces défauts. **0** : `on: [push, pull_request]` sans filtre de branche, ce qui fait tourner deux fois chaque push sur une branche qui a une PR ouverte.
- **Correction** : `push: { branches: [main] }` + `pull_request`. `paths-ignore: ['**.md', 'docs/**']`. Pour les jobs lourds : `if: github.event.pull_request.draft == false`, avec `types: [opened, synchronize, reopened, ready_for_review]`.
- **Piège** : un workflow sauté par un filtre `paths` laisse un *required check* en attente. Il faut un job de garde, ou un check non requis.
- **Quantification** : `events.push` sur les branches hors main ≈ runs en double × `job_min_per_run`.

### GHA-04 — `timeout-minutes` sur les jobs · P2 · S
- **2** : tous les jobs ont un `timeout-minutes` proportionné (2 à 3 fois leur durée normale). **1** : une partie. **0** : aucun.
- **Piège** : par défaut, un job bloqué tourne **360 minutes** avant d'être tué.

### GHA-05 — Planifications proportionnées · P1 si 0 · S
- Couvre les `schedule` en cron, ainsi que Dependabot et Renovate.
- **2** : aucun cron, ou au plus une exécution quotidienne avec un besoin évident ; Dependabot `weekly` ou `monthly` avec des `groups`. **1** : cron horaire, ou Dependabot `daily` sans `groups`. **0** : cron plus fréquent qu'une fois par heure sans justification.
- **Lecture d'un cron** : `*/5 * * * *` = 288 runs par jour ; `0 * * * *` = 24 ; `0 3 * * *` = 1.
- **Croiser avec le profil `data`** : la fraîcheur réellement nécessaire justifie-t-elle cette fréquence ?
- **Quantification** : runs par mois × `job_min_per_run`. Pour Dependabot : nombre de PR par mois × minutes de CI par PR.

### GHA-06 — Matrice proportionnée · P1 si 0 · M
- **2** : au plus 4 combinaisons, ou matrice réduite sur les PR et complète sur `main` ou en nightly. **1** : 5 à 12 combinaisons à chaque push. **0** : plus de 12 combinaisons à chaque push.
- **Correction** : réduire la matrice sur les PR :
  ```yaml
  os: ${{ github.event_name == 'pull_request' && fromJSON('["ubuntu-latest"]') || fromJSON('["ubuntu-latest","windows-latest","macos-latest"]') }}
  ```
- **Piège** : `fail-fast: false` laisse tourner toute la matrice même quand un job a déjà échoué. À réserver aux besoins de diagnostic.
- **Croiser avec le profil `library`**.

### GHA-07 — Runners adaptés · P1 si 0 · S
- **2** : `ubuntu-*` partout, sauf pour un besoin de plateforme réel (build iOS ou macOS, tests Windows). **1** : un job Windows ou macOS dont le besoin est discutable. **0** : macOS ou de grands runners pour du lint, des tests ou un build web.
- **Ordres de grandeur** : sur un dépôt privé, une minute macOS est facturée comme 10 minutes Linux, une minute Windows comme 2. Un runner auto-hébergé allumé en permanence consomme même à vide.
- **Quantification** : minutes macOS × 10, en équivalent minutes Linux.

### GHA-08 — Ne pas refaire le même travail · P2 · M
- **2** : l'installation et le build sont faits une fois puis partagés par artefact ou par cache, et les jobs coûteux (e2e, build d'images) passent après les jobs rapides (lint, tests unitaires) via `needs:`. **1** : un seul de ces deux points. **0** : le même build est refait dans au moins 3 jobs, et l'e2e part en parallèle du lint.
- **Piège** : paralléliser n'est pas gaspiller. Mais 5 jobs qui font chacun `npm ci && npm run build` font 5 fois le même travail.

### GHA-09 — Checkout minimal · P2 · S
- **2** : `actions/checkout` reste en profondeur par défaut (`fetch-depth: 1`), sauf pour un outil qui a besoin de l'historique (semantic-release, changelog, `git describe`). Pas de `lfs: true` ni de `submodules: recursive` sans usage. **0** : `fetch-depth: 0` dans des jobs qui n'utilisent pas l'historique.
- **Quantification** : à croiser avec REPO-04 (taille du pack git) × runs.

### GHA-10 — Artefacts sobres · P3, P2 si volumineux · S
- **2** : `retention-days` est explicite et adapté, et les artefacts sont ciblés. **1** : rétention par défaut (90 jours) sur des artefacts petits. **0** : `node_modules`, un dossier `build/` complet ou des images sont uploadés à chaque run avec la rétention par défaut.

### GHA-11 — Build Docker avec cache · P1 · S
- NA s'il n'y a pas de build d'image en CI.
- **2** : `docker/build-push-action` avec `cache-from: type=gha` et `cache-to: type=gha,mode=max`, ou un cache registry. **1** : cache partiel, par exemple `cache-from` sans `cache-to`. **0** : `docker build` brut, sans cache, à chaque run.
- Le contenu du Dockerfile relève de `green-docker`. Ici, on regarde seulement le cache en CI.

### GHA-12 — Échecs et relances maîtrisés · P2 · M
- NV si les stats sont indisponibles.
- **2** : `failure_rate` inférieur à 10 % sur les workflows principaux et `reruns` faibles. **1** : 10 à 25 %. **0** : plus de 25 %, ou des relances fréquentes, signe de tests instables (flaky).
- **Correction** : identifier les jobs qui échouent, et renvoyer vers `nodejs-testing-audit` ou le spécialiste de tests concerné.
- **Quantification** : (runs échoués + relances) × `job_min_per_run`.

## Étape 4 — Sortie

- **Orchestré** : écris `out` au format du contrat, avec `"skill": "green-github-actions"`, `"version": "0.1.0"` et les 12 checks, y compris les notes 2 avec leur preuve. Dans `finding`, nomme le ou les workflows. Dans `fix`, donne l'extrait YAML prêt à coller.
- **Autonome** : rapport Markdown dans la langue de l'utilisateur, avec le score CI, les actions classées (priorité, puis gain ÷ effort), les quick wins et, si les stats existent, le total de minutes-jobs par mois.
