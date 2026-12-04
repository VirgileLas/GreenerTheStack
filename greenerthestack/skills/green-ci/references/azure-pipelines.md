# Azure Pipelines — syntaxe des règles CI

**Fichiers** : `azure-pipelines.yml` (ou tout `*.yml` référencé comme pipeline), et les gabarits inclus (`template:`, `extends:`). Les pipelines « classiques » (éditeur graphique) ne sont pas dans le dépôt : signale-les comme non couverts si l'utilisateur en mentionne.
```bash
git -C <repo> ls-files 'azure-pipelines*.yml' '.azure-pipelines/*' '.azuredevops/*'
```

**Historique** : pas de script fourni. `az pipelines runs list` (extension `azure-devops`, authentifiée, lecture seule) peut le donner ; sinon CI-12 est `NV`.

| Règle | Où regarder | Correction type | Défaut à connaître |
|---|---|---|---|
| CI-01 | `pr: autoCancel:` ; `trigger: batch:` pour les pushes | `trigger: { batch: true }` sur les branches très actives | `autoCancel` activé par défaut pour les PR ; les pushes ne sont pas annulés |
| CI-02 | tâche `Cache@2` : `key` avec le fichier de verrouillage, `path` | voir ci-dessous | aucun cache |
| CI-03 | `trigger:` et `pr:` : `branches`, `paths` (`include` / `exclude`), `pr: drafts:` | `pr: { drafts: false }` ; `paths: { exclude: [docs/*, '*.md'] }` | sans `trigger:`, **chaque branche** déclenche le pipeline |
| CI-04 | `timeoutInMinutes:` par job | `timeoutInMinutes: 15` | **60 minutes** sur les agents hébergés |
| CI-05 | `schedules: - cron:` avec `always:` | `always: false` : ne tourne que s'il y a eu des changements | `always: false` par défaut ; `always: true` relance sans changement |
| CI-06 | `strategy: matrix:` et `maxParallel` | matrice réduite sur PR (`condition:` sur `Build.Reason`) | — |
| CI-07 | `pool: vmImage:` (`macOS-*`, `windows-*`) ; pools d'agents auto-hébergés | `vmImage: ubuntu-latest` | agents auto-hébergés allumés en permanence |
| CI-08 | `dependsOn:`, `PublishPipelineArtifact` / `DownloadPipelineArtifact` | build une fois, artefact partagé | sans `dependsOn`, les jobs d'un stage partent en parallèle |
| CI-09 | `steps: - checkout: self` avec `fetchDepth`, `lfs`, `submodules` | `fetchDepth: 1` | profondeur 1 pour les pipelines récents ; **historique complet sur les anciens** : vérifier |
| CI-10 | politique de rétention du projet (paramètres), pas dans le YAML | rétention courte pour les runs de PR | **réglage hors dépôt** : `NV` si rien n'est visible |
| CI-11 | tâche `Docker@2` (sans cache), ou `docker buildx` avec `--cache-from` / `--cache-to type=registry` | cache dans le registre (ACR) | aucun cache |
| CI-12 | `az pipelines runs list`, Analytics | — | `NV` sans historique |

**CI-02**, cache npm :
```yaml
variables:
  npm_config_cache: $(Pipeline.Workspace)/.npm
steps:
  - task: Cache@2
    inputs:
      key: 'npm | "$(Agent.OS)" | package-lock.json'
      path: $(npm_config_cache)
  - script: npm ci
```
