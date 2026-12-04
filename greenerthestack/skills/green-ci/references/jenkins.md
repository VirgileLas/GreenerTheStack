# Jenkins — syntaxe des règles CI

**Fichiers** : `Jenkinsfile` (pipeline déclaratif ou scripté), et les bibliothèques partagées appelées (`@Library`) si elles sont dans le dépôt. Les jobs « freestyle » configurés dans l'interface ne sont pas dans le dépôt : signale-les comme non couverts si l'utilisateur en mentionne.
```bash
git -C <repo> ls-files '*Jenkinsfile*' 'jenkins/*' 'vars/*.groovy'
```

**Historique** : pas de script fourni ; l'API du serveur Jenkins demande un accès. CI-12 est `NV` sauf chiffres donnés par l'utilisateur.

| Règle | Où regarder | Correction type | Défaut à connaître |
|---|---|---|---|
| CI-01 | `options { disableConcurrentBuilds(abortPrevious: true) }`, étapes `milestone` | `disableConcurrentBuilds(abortPrevious: true)` hors branche principale | les builds d'une même branche s'empilent |
| CI-02 | pas de cache intégré : volume monté sur l'agent Docker (`args '-v $HOME/.npm:/root/.npm'`), plugin de cache (Job Cacher), espace de travail persistant | volume ou plugin de cache, clé sur le fichier de verrouillage | agent éphémère = tout réinstallé à chaque build |
| CI-03 | `when { changeset 'src/**' }`, `when { branch 'main' }`, `when { changeRequest() }` ; découverte des branches et PR du multibranch | `when { changeset … }` sur les étapes lourdes | toutes les étapes tournent |
| CI-04 | `options { timeout(time: 30, unit: 'MINUTES') }` (pipeline ou étape) | `timeout` par étape longue | **aucun délai** : un build bloqué tourne indéfiniment |
| CI-05 | `triggers { cron('H 3 * * *') }`, **`pollSCM('H/5 * * * *')`** : sondage du dépôt | webhook à la place de `pollSCM` ; `H` pour étaler les crons | `pollSCM` interroge le dépôt même sans changement : compte comme une planification |
| CI-06 | bloc `matrix { axes { … } }` | réduire les axes sur les PR (`when` dans la matrice) | — |
| CI-07 | `agent { label 'macos' }`, `agent { docker { … } }` ; agents permanents ou dans le cloud | label Linux ; agents cloud avec arrêt après inactivité | agents statiques allumés en permanence |
| CI-08 | `stash` / `unstash`, `parallel`, ordre des `stage` ; `failFast true` ou `options { parallelsAlwaysFailFast() }` | build une fois puis `stash` ; e2e après lint et tests unitaires | les branches `parallel` continuent après un échec |
| CI-09 | `checkout scm` ; `checkout([… extensions: [cloneOption(shallow: true, depth: 1, noTags: true)]])` ; `options { skipDefaultCheckout() }` | clone superficiel | **historique complet** |
| CI-10 | `options { buildDiscarder(logRotator(numToKeepStr: '20', artifactNumToKeepStr: '5')) }`, `archiveArtifacts` | `buildDiscarder` explicite | **tout est conservé** sans `buildDiscarder` |
| CI-11 | `docker build` avec `--cache-from`, BuildKit `--cache-to type=registry` | cache dans un registre | aucun cache sur un agent éphémère |
| CI-12 | historique des builds (interface ou API) | — | `NV` sans accès |
