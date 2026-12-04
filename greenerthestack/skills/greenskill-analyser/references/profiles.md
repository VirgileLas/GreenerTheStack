# Profils de projet — pièges à couvrir

`scan.py` déduit les `project_types` d'un dépôt (heuristique validée par le juge, greenskill-analyser, à l'étape 1). Chaque spécialiste lit les sections des types du dépôt et couvre les pièges qui relèvent de sa techno, en plus de ses règles propres. Les poids par domaine sont définis dans `scan.py` (`BASE_WEIGHTS`, `TYPE_WEIGHTS`).

## api — service backend
- N+1 : requête en boucle au lieu d'un `JOIN`, d'un `include` ou d'un batch.
- Listes sans pagination ni limite ; `SELECT *` et payloads plus gros que ce que le client utilise.
- Pas de compression HTTP ; pas de cache (en-têtes HTTP, cache applicatif) sur des données stables.
- Polling client là où un webhook, du SSE ou un WebSocket suffirait.
- Appels sortants sans timeout ; retries sans backoff, sans jitter ni plafond (tempête de retries).
- Connexions DB non poolées, ou un pool recréé à chaque requête.
- Logs verbeux en prod : niveau debug, payloads entiers loggés à chaque requête.
- Crons et health checks plus fréquents que nécessaire.

## frontend — application web
- Bundle JS : pas de code splitting, dépendances lourdes importées en entier (moment, lodash), tree-shaking cassé.
- Images : formats anciens (pas de webp/avif), dimensions non adaptées, pas de lazy-loading.
- Polices : trop de graisses, pas de woff2 ni de subset.
- Scripts tiers et trackers chargés sur toutes les pages.
- Rendu client pour un contenu statique (SSG/SSR possible).
- Assets sans hash ni `Cache-Control: immutable`.
- Refetch agressif : `refetchInterval` court, `refetchOnWindowFocus` partout, polling.
- Vidéo ou animation en lecture automatique ; source maps publiées en prod.

## library — paquet publié
- Dépendances runtime qui devraient être des `peerDependencies` ou des `devDependencies`.
- Dépendance lourde pour un helper de quelques lignes.
- Paquet publié trop gros : pas de champ `files` ni de `.npmignore`, tests et fixtures publiés.
- Pas tree-shakable : CJS seul, `sideEffects` absent.
- Matrice CI disproportionnée (toutes les versions × tous les OS à chaque push).

## cli — outil en ligne de commande
- Démarrage lent : imports lourds chargés au lancement plutôt qu'à la demande.
- Dépendances lourdes pour du parsing d'arguments ou de l'affichage.
- Travail refait à chaque appel alors qu'il pourrait être mis en cache.

## data — pipelines et traitements
- Jobs planifiés plus fréquents que la fraîcheur réellement requise.
- Rechargement complet au lieu d'un traitement incrémental.
- Lecture de colonnes inutiles ; CSV ou JSON là où Parquet conviendrait ; pas de partitionnement.
- Recalcul sans cache ni checkpoint après un échec.
- Données intermédiaires sans rétention ; notebooks versionnés avec leurs sorties lourdes.
- Clusters ou workers toujours allumés.

## iac — infrastructure as code
- Instances surdimensionnées, pas d'autoscaling.
- Environnements de dev ou de staging allumés 24/7.
- Logs, buckets et snapshots sans politique de rétention ni lifecycle.
- Région choisie sans regarder l'intensité carbone, quand la latence le permet.

## unknown
Aucun piège spécifique : les spécialistes appliquent seulement leurs propres règles. Le juge demande à l'utilisateur le type de projet si le README ne permet pas de le déduire.
