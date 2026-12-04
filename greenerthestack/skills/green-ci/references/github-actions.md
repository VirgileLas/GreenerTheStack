# GitHub Actions — syntaxe des règles CI

**Fichiers** : `.github/workflows/*.yml`, actions composites locales `.github/actions/*/action.yml`, `.github/dependabot.yml`, `renovate.json` ou `.github/renovate.json`.
```bash
git -C <repo> ls-files .github/workflows .github/actions .github/dependabot.yml renovate.json .github/renovate.json
```
Suis les workflows réutilisables (`uses: ./.github/workflows/…`). Note pour chaque job : déclencheurs, `runs-on`, matrice, étapes d'installation, `timeout-minutes`, `if:`, `needs:`.

**Historique** : `scripts/gh_stats.py` (lecture seule, via `gh`, 30 derniers jours) : runs, événements, durée médiane, taux d'échec, relances, runs superposés non annulés, minutes-jobs du dernier run réussi et ses étapes les plus longues.

| Règle | Où regarder | Correction type | Défaut à connaître |
|---|---|---|---|
| CI-01 | `concurrency:` au niveau du workflow ou du job | voir ci-dessous | aucune annulation |
| CI-02 | `actions/setup-node` (`cache: npm\|yarn\|pnpm`), `setup-python` (`cache: pip\|poetry\|pipenv`), `setup-java` (`cache: maven\|gradle`), `setup-go` v4+, `actions/cache` avec `hashFiles('**/package-lock.json')` | `cache: npm` sur `setup-node` | `setup-go` v4+ cache par défaut |
| CI-03 | `on:` ; `push.branches`, `paths`, `paths-ignore` ; `on: [push, pull_request]` sans filtre = double run | `push: { branches: [main] }` + `pull_request` ; jobs lourds : `if: github.event.pull_request.draft == false` avec `types: [opened, synchronize, reopened, ready_for_review]` | — |
| CI-04 | `timeout-minutes:` par job | `timeout-minutes: 15` | **360 minutes** |
| CI-05 | `on.schedule[].cron` ; `dependabot.yml` : `schedule.interval`, `groups` | cron quotidien ; Dependabot `weekly` + `groups` | — |
| CI-06 | `strategy.matrix`, `fail-fast` | matrice réduite sur PR, voir ci-dessous | `fail-fast: true` |
| CI-07 | `runs-on:` (`macos-*`, `windows-*`, grands runners) | `ubuntu-latest` | dépôt privé : macOS ×10, Windows ×2 |
| CI-08 | `needs:`, `actions/upload-artifact` / `download-artifact` | build une fois, artefact partagé ; e2e `needs: [lint, unit]` | — |
| CI-09 | `actions/checkout` : `fetch-depth`, `lfs`, `submodules` | retirer `fetch-depth: 0` hors besoin d'historique | `fetch-depth: 1` |
| CI-10 | `actions/upload-artifact` : `retention-days` | `retention-days: 7` | **90 jours** (réglage du dépôt) |
| CI-11 | `docker/build-push-action` : `cache-from`, `cache-to` | `cache-from: type=gha` + `cache-to: type=gha,mode=max` | aucun cache |
| CI-12 | `gh_stats.py` : `failure_rate`, `reruns` | — | — |

**CI-01**, sans annuler un déploiement sur `main` :
```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}
```

**CI-06**, matrice réduite sur les PR :
```yaml
os: ${{ github.event_name == 'pull_request' && fromJSON('["ubuntu-latest"]') || fromJSON('["ubuntu-latest","windows-latest","macos-latest"]') }}
```

**Quantifications avec `gh_stats.py`** : CI-01 `superseded_not_cancelled` × `median_wall_min` × jobs ; CI-02 durée de l'étape d'installation dans `jobs[].steps` × runs par mois ; CI-03 `events.push` hors branche principale × `job_min_per_run` ; CI-12 (échecs + relances) × `job_min_per_run`.
