# Bitbucket Pipelines — syntaxe des règles CI

**Fichiers** : `bitbucket-pipelines.yml` (sections `pipelines: default`, `branches`, `pull-requests`, `tags`, `custom`, et `definitions:` pour les caches, services et étapes réutilisées).
```bash
git -C <repo> ls-files bitbucket-pipelines.yml
```

**Historique** : pas de script fourni ; API Bitbucket (jeton requis). CI-12 est `NV` sauf chiffres donnés par l'utilisateur.

| Règle | Où regarder | Correction type | Défaut à connaître |
|---|---|---|---|
| CI-01 | rien dans le fichier ne l'exprime | arrêter les pipelines obsolètes à la main, ou vérifier si un réglage de dépôt existe | **vérifier la documentation** ; `NV` par défaut |
| CI-02 | `caches:` sur les étapes ; caches prédéfinis (`node`, `pip`, `maven`, `gradle`, `docker`) ; caches personnalisés dans `definitions: caches:` avec `key: files:` | voir ci-dessous | le cache prédéfini `node` garde `node_modules`, inutile avec `npm ci` |
| CI-03 | `default:` (toutes les branches non listées) **et** `pull-requests:` : double pipeline ; `condition: changesets: includePaths:` | branches listées dans `branches:`, `pull-requests:` pour le reste ; `changesets` sur les étapes lourdes | `default` tourne sur chaque push |
| CI-04 | `options: max-time:` (global) ou `max-time:` par étape | `max-time: 20` | **120 minutes** |
| CI-05 | pipelines `custom:` déclenchés par une planification réglée dans l'interface | une planification quotidienne | **réglage hors dépôt** : `NV` si rien n'est visible |
| CI-06 | pas de matrice : étapes `parallel:` dupliquées | ne dupliquer que pour un vrai besoin de plateforme | — |
| CI-07 | `size: 2x \| 4x \| 8x` ; `runs-on:` (runners auto-hébergés, macOS) | `size` par défaut sauf besoin mesuré | `size: 2x` compte double en minutes |
| CI-08 | `artifacts:` transmis aux étapes suivantes ; `artifacts: download: false` | build une fois, artefact ; `download: false` sur les étapes qui n'en ont pas besoin | chaque étape télécharge les artefacts des précédentes |
| CI-09 | `clone: depth:`, `clone: lfs:`, `clone: enabled:` | `clone: { depth: 1 }` ; `enabled: false` pour une étape sans code | profondeur **50** |
| CI-10 | `artifacts:` | ne publier que l'utile | conservation fixe (14 jours) : seule la taille compte |
| CI-11 | `services: [docker]` + `caches: [docker]`, ou BuildKit avec cache dans un registre | cache `docker` ou registre | aucun cache |
| CI-12 | API des pipelines | — | `NV` sans accès |

**CI-02**, cache npm sur le fichier de verrouillage :
```yaml
definitions:
  caches:
    npm:
      key:
        files: [package-lock.json]
      path: ~/.npm
pipelines:
  default:
    - step:
        caches: [npm]
        script: [npm ci --prefer-offline]
```
