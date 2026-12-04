# GitLab CI — syntaxe des règles CI

**Fichiers** : `.gitlab-ci.yml` et tout ce qu'il inclut (`include:` local, `template:`, `project:`) ; suis les `extends:` et les ancres YAML (`<<: *defaults`). Les clés `default:` s'appliquent à tous les jobs.
```bash
git -C <repo> ls-files .gitlab-ci.yml '.gitlab/*' '*.gitlab-ci.yml'
```

**Historique** : pas de script fourni. Si `glab` est installé et authentifié, `glab ci list` en lecture seule donne les derniers pipelines ; sinon CI-12 est `NV` et les gaspillages restent qualitatifs.

| Règle | Où regarder | Correction type | Défaut à connaître |
|---|---|---|---|
| CI-01 | `interruptible: true` sur les jobs (ou dans `default:`) ; réglage du projet « Auto-cancel redundant pipelines » | `default: { interruptible: true }`, et `interruptible: false` sur les jobs de déploiement | réglage du projet activé par défaut, mais sans effet sur les jobs non `interruptible` |
| CI-02 | `cache:` avec `key: { files: [package-lock.json] }` et `paths:` | voir ci-dessous | aucun cache |
| CI-03 | `workflow: rules:` ; `rules: changes:` ; pipelines de branche **et** de merge request pour un même commit | voir ci-dessous | double pipeline si `rules` mélange branches et MR sans garde |
| CI-04 | `timeout:` par job | `timeout: 15m` | délai du projet, **60 minutes** par défaut (réglage) |
| CI-05 | planifications : réglées dans l'interface (CI/CD → Schedules), visibles dans le fichier seulement par `if: $CI_PIPELINE_SOURCE == "schedule"` | une planification quotidienne ; jobs lourds exclus des planifications | **réglage hors dépôt** : `NV` si rien n'est visible |
| CI-06 | `parallel: matrix:` | réduire sur les MR avec `rules:` | — |
| CI-07 | `tags:` (choix du runner) ; runners SaaS `saas-macos-*`, `saas-windows-*` ; runners auto-hébergés permanents | runner Linux par défaut | multiplicateur de coût des minutes selon le runner (documentation GitLab) |
| CI-08 | `needs:` (graphe de jobs), `artifacts:`, `dependencies:` ; `stages:` | build une fois, `artifacts` + `needs` | sans `needs`, un stage attend tout le stage précédent |
| CI-09 | `variables: GIT_DEPTH`, `GIT_STRATEGY`, `GIT_SUBMODULE_STRATEGY`, `GIT_LFS_SKIP_SMUDGE` | `GIT_DEPTH: "1"` hors besoin d'historique ; `GIT_STRATEGY: none` pour un job sans code | profondeur **20** pour les projets récents (réglage du projet) |
| CI-10 | `artifacts: expire_in:` | `expire_in: 1 week` | défaut de l'instance (**30 jours** sur GitLab.com) |
| CI-11 | `docker build` avec `--cache-from`, BuildKit `--cache-to type=registry`, Kaniko `--cache=true` | cache dans le registre du projet | aucun cache |
| CI-12 | `glab ci list`, ou API des pipelines | — | `NV` sans historique |

**CI-02**, cache npm sur le fichier de verrouillage :
```yaml
cache:
  key:
    files: [package-lock.json]
  paths: [.npm/]
before_script:
  - npm ci --cache .npm --prefer-offline
```

**CI-03**, un seul pipeline par commit (MR si elle existe, sinon branche) :
```yaml
workflow:
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
    - if: $CI_COMMIT_BRANCH && $CI_OPEN_MERGE_REQUESTS
      when: never
    - if: $CI_COMMIT_BRANCH
```
