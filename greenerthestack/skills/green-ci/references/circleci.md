# CircleCI — syntaxe des règles CI

**Fichiers** : `.circleci/config.yml`, et les configurations continuées (configuration dynamique, `setup: true`) présentes dans `.circleci/`. Les orbs (`orbs:`) cachent des étapes : lis ce qu'elles font avant de noter (par exemple `node/install-packages` gère déjà un cache).
```bash
git -C <repo> ls-files .circleci
```

**Historique** : pas de script fourni ; Insights (interface ou API, jeton requis). CI-12 est `NV` sauf chiffres donnés par l'utilisateur.

| Règle | Où regarder | Correction type | Défaut à connaître |
|---|---|---|---|
| CI-01 | réglage du projet « Auto-cancel redundant workflows » | l'activer (hors branche principale) | **réglage hors dépôt** : `NV` si rien n'est visible |
| CI-02 | `restore_cache` / `save_cache` avec `key: v1-deps-{{ checksum "package-lock.json" }}` ; orbs qui cachent | voir ci-dessous | aucun cache |
| CI-03 | `workflows: … filters: branches: only / ignore` ; filtrage par chemins via l'orb `path-filtering` (configuration dynamique) | `path-filtering` dans un monorepo | tout tourne à chaque push |
| CI-04 | `no_output_timeout` sur les étapes `run` | `no_output_timeout` adapté sur les étapes longues | **10 minutes sans sortie** ; durée maximale d'un job selon le plan |
| CI-05 | planifications (interface ou API) ; ancienne syntaxe `triggers: - schedule: cron:` dans `workflows` | une planification quotidienne | réglage hors dépôt pour les planifications récentes |
| CI-06 | `matrix: parameters:` sur un job de workflow | réduire les paramètres sur les branches de PR | — |
| CI-07 | `resource_class:`, exécuteur `macos:`, `windows` | la plus petite `resource_class` suffisante, Linux | crédits par minute selon la classe de ressource |
| CI-08 | `persist_to_workspace` / `attach_workspace`, `requires:` | build une fois, espace de travail partagé | sans `requires`, les jobs d'un workflow partent en parallèle |
| CI-09 | étape `checkout` | clone superficiel maison si l'historique est inutile | options de profondeur du `checkout` intégré : **vérifier la documentation** de la version utilisée |
| CI-10 | `store_artifacts` ; rétention réglée au niveau de l'organisation | rétention courte | **réglage hors dépôt** (30 jours par défaut) |
| CI-11 | `setup_remote_docker: docker_layer_caching: true`, ou BuildKit avec cache dans un registre | cache de couches | aucun cache |
| CI-12 | Insights | — | `NV` sans accès |

**CI-02**, cache npm :
```yaml
- restore_cache:
    keys: [v1-npm-{{ checksum "package-lock.json" }}]
- run: npm ci --cache ~/.npm --prefer-offline
- save_cache:
    key: v1-npm-{{ checksum "package-lock.json" }}
    paths: [~/.npm]
```
