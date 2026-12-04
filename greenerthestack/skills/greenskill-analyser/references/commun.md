# Règles communes à tous les langages (COM)

Ces structures gaspillent des ressources quel que soit le langage. Ce sont souvent les plus coûteuses : un aller-retour réseau ou base de données coûte des millions de fois plus qu'une instruction CPU.

**Ordre de grandeur pour prioriser**
- Une requête réseau ou BDD coûte de 0,1 à 100 ms.
- Une lecture disque, de quelques µs à quelques ms.
- Une allocation, quelques dizaines de ns. Une instruction, moins d'une ns.

Corriger **une I/O dans une boucle** ou une **complexité quadratique** passe donc toujours avant une micro-optimisation.

Format de chaque règle : **Confirmer** (ce qu'il faut vérifier en lisant le code) · **Pourquoi** · **Corriger** · **Ne pas corriger si** · **Mesurer**.
« detect.py : oui » signifie que le script propose des candidats ; « non » signifie que la règle se cherche en lisant les chemins chauds.

---

## COM-01 · Appel réseau / HTTP dans une boucle · réseau, CPU · élevé · detect.py : oui
- **Confirmer** : l'appel est exécuté à chaque itération, et la collection parcourue peut dépasser quelques éléments.
- **Pourquoi** : N allers-retours au lieu d'un seul. Chacun coûte une latence, une sérialisation, souvent une poignée de main TLS, et de la charge côté serveur.
- **Corriger**, dans cet ordre de préférence :
  1. **un endpoint batch** : `GET /items?ids=1,2,3`, un `POST /items/search` ;
  2. **un cache** si les mêmes identifiants reviennent ;
  3. sinon, des **appels concurrents avec une limite de concurrence**.
  ```text
  avant : for id in ids: item = api.get(f"/items/{id}")
  après : items = api.get("/items", params={"ids": ",".join(ids)})
  ```
- **Ne pas corriger si** : chaque appel dépend du résultat du précédent (pagination par curseur), ou la boucle fait 1 à 3 itérations fixes.
- **Mesurer** : le nombre d'appels sortants avant/après (logs, compteur, intercepteur), puis la durée totale.

## COM-02 · Requête base de données dans une boucle (N+1) · I/O, réseau · élevé · detect.py : oui (y compris via les modèles ORM déclarés dans le projet ; chargement paresseux : COM-15)
- **Confirmer** : une requête (ORM ou SQL) est exécutée pour chaque élément d'une liste obtenue par une requête précédente. Penser aussi au chargement paresseux (lazy loading) déclenché dans la boucle par l'accès à une relation.
- **Pourquoi** : 1 + N requêtes au lieu d'1 ou 2. C'est le premier gaspillage des applications web.
- **Corriger** : une jointure ou un chargement anticipé (`Include`, `JOIN FETCH`, `select_related`, `prefetch_related`, `include` Prisma, `populate` Mongoose), une requête `WHERE id IN (...)`, puis une association en mémoire via un dictionnaire. Pour les écritures en boucle : une opération groupée (`bulkWrite`, `saveAll`, `executemany`, `AddRange` + un seul `SaveChanges`, `INSERT` multi-lignes).
  ```text
  avant : for o in orders: o.customer = db.query("SELECT * FROM customers WHERE id = ?", o.customer_id)
  après : customers = {c.id: c for c in db.query("SELECT ... WHERE id IN (...)", ids)}
          for o in orders: o.customer = customers[o.customer_id]
  ```
- **Ne pas corriger si** : la boucle traite par lots volontairement (pagination d'un gros volume), ou la requête dépend du résultat de la précédente.
- **Mesurer** : activer le log SQL et compter les requêtes avant/après (N+1 → 1 ou 2).

## COM-03 · Attente active / `sleep` dans une boucle (polling) · CPU, réseau · moyen · detect.py : oui
- **Confirmer** : la boucle attend un état en sondant à intervalle fixe (fichier, statut d'un job, API, file).
- **Pourquoi** : du travail et des réveils pour rien la plupart du temps. Sans pause, c'est même une attente active à 100 % CPU.
- **Corriger** : un mécanisme événementiel (callback, webhook, SSE/WebSocket, `LISTEN/NOTIFY`, file de messages, `FileSystemWatcher`/`watchdog`/`fs.watch`, `await` sur une promesse ou une tâche). À défaut : un backoff exponentiel plafonné, et l'arrêt du sondage quand personne ne regarde.
- **Ne pas corriger si** : l'API externe n'offre que le polling. On applique alors seulement le backoff et un plafond.

## COM-04 · Ouverture / lecture / écriture de fichier dans une boucle · I/O · moyen · detect.py : oui
- **Confirmer** : le même fichier est ouvert ou relu à chaque itération, ou on écrit ligne par ligne en rouvrant le fichier.
- **Pourquoi** : des appels système et des ouvertures répétés, sans tampon.
- **Corriger** : ouvrir une fois hors de la boucle, écrire via un flux bufferisé, lire une fois puis indexer en mémoire.
- **Ne pas corriger si** : chaque itération traite un fichier **différent** (c'est le travail demandé).

## COM-05 · Log ou affichage dans une boucle chaude · I/O, CPU · faible · detect.py : oui
- **Confirmer** : la boucle est longue ou très fréquente, et le log est au niveau info ou debug.
- **Pourquoi** : formatage, verrou et écriture à chaque tour. Le log devient le coût dominant.
- **Corriger** : un log agrégé après la boucle (compteurs), un niveau debug avec formatage paresseux, ou un échantillonnage.
- **Ne pas corriger si** : c'est un script ponctuel dont la progression est utile, avec peu d'itérations.

## COM-06 · `SELECT *` · I/O, mémoire, réseau · moyen · detect.py : oui
- **Confirmer** : le code n'utilise qu'une partie des colonnes, ou la table contient des colonnes volumineuses (texte, blob, JSON).
- **Corriger** : lister les colonnes utiles, ou utiliser une projection ORM (`Select(x => new {...})`, `values()`/`only()`, DTO JPQL, `select` Prisma).
- **Ne pas corriger si** : toutes les colonnes sont effectivement utilisées et la table est étroite.

## COM-07 · Chargement complet en mémoire au lieu d'un flux · mémoire · moyen · detect.py : oui
- **Confirmer** : le fichier, la réponse ou le résultat peut être gros, et le traitement est séquentiel (ligne par ligne, élément par élément).
- **Pourquoi** : le pic mémoire est proportionnel à la taille de la donnée, d'où GC, swap ou crash.
- **Corriger** : itérer en flux (`for line in f`, `File.ReadLines`, `Files.lines`, `readline`/streams Node, curseurs BDD, `yield`).
- **Ne pas corriger si** : la donnée est petite et bornée (configuration), ou elle doit de toute façon être entièrement en mémoire (tri global).

## COM-08 · Calcul invariant refait à chaque itération · CPU · moyen · detect.py : non
- **Chercher** : dans le corps ou la condition d'une boucle, une expression qui ne dépend pas de la variable de boucle (parsing d'une config, compilation d'un modèle, `toLowerCase()` de la valeur cherchée, longueur recalculée par parcours, requête).
- **Corriger** : la calculer une fois avant la boucle.

## COM-09 · Objet coûteux recréé à chaque appel · CPU, mémoire, réseau · moyen · detect.py : partiel (règles par langage)
- **Chercher** : un client HTTP, une connexion BDD, un sérialiseur (ObjectMapper, JsonSerializerOptions), une regex, un formateur de date ou un parseur XML créé dans une méthode appelée souvent.
- **Corriger** : une instance partagée (champ statique, singleton, injection de dépendance), si l'objet est thread-safe. Sinon : un pool, ou une instance par thread.

## COM-10 · Résultat recalculé ou refetché sans cache · CPU, réseau · moyen · detect.py : non
- **Chercher** : la même fonction pure appelée avec les mêmes arguments, ou la même ressource distante relue à chaque requête alors qu'elle change rarement.
- **Corriger** : mémoïsation (`functools.lru_cache`, `Map`, `IMemoryCache`, Caffeine), cache HTTP (`ETag`, `Cache-Control`), avec une durée de vie et une taille bornées.
- **Ne pas corriger si** : la donnée doit être fraîche à chaque fois, ou le cache grossirait sans limite.

## COM-11 · Requête non bornée (pas de pagination ni de limite) · I/O, mémoire · élevé · detect.py : non
- **Chercher** : un `findAll()`, un `.all()`, un `SELECT` sans `LIMIT`, ou un endpoint de liste qui renvoie toute la table.
- **Corriger** : pagination (`LIMIT/OFFSET`, keyset), filtres côté base, `Pageable`, `Skip/Take`.

## COM-12 · Retries sans backoff ni plafond · réseau, CPU · élevé · detect.py : non
- **Chercher** : une boucle de nouvelles tentatives sans délai croissant, sans nombre maximal, ou sur des erreurs non transitoires (4xx).
- **Pourquoi** : une tempête de retries amplifie la panne qu'elle subit.
- **Corriger** : backoff exponentiel avec jitter, plafond de tentatives, retry uniquement sur les erreurs transitoires (timeouts, 5xx, 429 en respectant `Retry-After`), et un circuit breaker si le pattern est répandu.

## COM-13 · Algorithme quadratique : deux collections croisées par boucles imbriquées · CPU · élevé · detect.py : partiel (recherche linéaire en boucle)
- **Chercher** : `for a in A: for b in B: if a.key == b.key` ; une recherche (`contains`, `find`, `in`, `indexOf`) dans une liste à l'intérieur d'une boucle ; une suppression de doublons par comparaison deux à deux.
- **Corriger** : un index préalable (dictionnaire ou ensemble sur la clé) : O(n·m) → O(n + m).
  ```text
  avant : for a in A: match = next(b for b in B if b.id == a.b_id)
  après : by_id = {b.id: b for b in B}; for a in A: match = by_id[a.b_id]
  ```
- **Ne pas corriger si** : les deux collections sont petites par construction (moins de quelques dizaines d'éléments). L'index coûterait plus qu'il ne rapporte.

## COM-14 · Sérialisation / copie répétée · CPU, mémoire · moyen · detect.py : partiel
- **Chercher** : le même objet sérialisé en JSON plusieurs fois (log, cache, réponse), des copies profondes défensives à chaque appel, des conversions aller-retour (liste → tableau → liste).
- **Corriger** : sérialiser une fois et réutiliser ; copie superficielle ciblée ; structures immuables.

## COM-15 · Relation chargée à la demande dans une boucle (N+1 implicite) · I/O · élevé · detect.py : oui
- **Confirmer** : l'accès (`o.customer`, `o.getCustomer()`, `o.Customer`, `o.comment_set.all()`) vise bien une relation ORM déclarée paresseuse, sur des éléments issus d'une requête, et la requête d'origine ne la charge pas déjà (`select_related`, `prefetch_related`, `joinedload`, `selectinload`, `Include`, `JOIN FETCH`, `@EntityGraph`, `include` Sequelize). Le script relève les relations déclarées dans le projet (SQLAlchemy `relationship`, Django `ForeignKey` et `related_name`, JPA `@ManyToOne`…, EF `virtual`, Sequelize `belongsTo`…) et exclut celles déjà chargées d'avance (`lazy="selectin"`, `FetchType.EAGER`). Un homonyme sur un objet qui n'est pas une entité (DTO, dictionnaire) est un faux positif.
- **Pourquoi** : aucun appel visible, mais une requête par élément. Le N+1 le plus fréquent, et le plus difficile à voir en relecture.
- **Corriger** : charger la relation avec la liste, selon l'ORM : PY-14, JAVA-12, CS-14, JS-12.
- **Ne pas corriger si** : la boucle s'arrête après un ou deux éléments, ou la relation n'est lue que sous une condition rare.
- **Mesurer** : compter les requêtes du point d'entrée avant/après (log SQL).

## COM-16 · Résolveur de champ GraphQL sans DataLoader · I/O · élevé · detect.py : oui (couche 2, chaîne « implicite »)
- **Confirmer** : le résolveur s'exécute une fois par élément parent (`@ResolveField` Nest, `@SchemaMapping` Spring, `resolve_x` Graphene sur un type qui n'est pas `Query` ni `Mutation`), et il fait une I/O sans passer par un chargeur groupé. Un résolveur racine (`Query.resolve_users`) est une fausse piste.
- **Pourquoi** : une liste de N parents déclenche N requêtes pour ce champ, sans boucle dans le code : la boucle est dans le moteur GraphQL.
- **Corriger** : un `DataLoader` par requête HTTP (`dataloader` en JS, `aiodataloader` ou `strawberry.dataloader` en Python), `@BatchMapping` en Spring GraphQL, ou un chargement joint de la relation au niveau du parent.
- **Mesurer** : compter les requêtes pour une requête GraphQL qui liste N parents avec ce champ.

## COM-17 · Colonne de jointure, de filtre ou de tri sans index · I/O, CPU · moyen (élevé sur une grosse table très lue) · detect.py : oui (`.sql`, modèles SQLAlchemy, SQL des mappers, `@Select`, `@Query`, chaînes SQL)
- **Confirmer** : la colonne sert bien dans une jointure, un `WHERE` ou un `ORDER BY` d'une requête fréquente (le candidat cite le premier usage vu), aucun index ne l'a en tête (vérifier les migrations suivantes et les index créés hors du dépôt, par un DBA ou un outil), et la table n'est pas minuscule par construction. Ne sont pas des faux positifs : la 2ᵉ colonne d'une clé primaire composée (`primary key(article_id, user_id)` n'indexe pas `user_id` seul), une clé étrangère SQLAlchemy ou JPA (ni l'un ni l'autre ne crée d'index). Sont des faux positifs : une clé étrangère **déclarée** sous MySQL/InnoDB (index créé automatiquement), un `ForeignKey` Django (`db_index=True` par défaut), une table de référence de quelques lignes.
- **Pourquoi** : sans index, chaque requête parcourt toute la table (ou la jointure fait un produit filtré). Le coût croît avec la table, à chaque appel ; c'est souvent le 2ᵉ gain après les N+1 (spring : −20 % de CPU en plus des corrections du code).
- **Corriger** : **une nouvelle migration** (`V2__index.sql`, `op.create_index`, `index=True` + migration Alembic), jamais une migration déjà appliquée. Un index composé quand filtre et tri vont ensemble (`comments(article_id, created_at)`). Avant d'écrire la migration :
  1. chercher les **COM-19** sur la table : un index peut changer l'ordre de fait d'un `LIMIT` sans `ORDER BY`, donc le résultat ;
  2. prendre les **instantanés avant** (étape 8 du SKILL.md) ;
  3. dans la salve de questions (étape 5) : « ajouter un `ORDER BY` selon la spécification, ou garder l'ordre de fait ? ».
- **Ne pas corriger si** : la table reste petite (référentiel), ou elle est surtout écrite et rarement lue (chaque index coûte à l'écriture).
- **Mesurer** : en deux temps, **code puis index**, pour attribuer chaque gain ; `EXPLAIN` (ou `EXPLAIN ANALYZE`) avant/après sur la requête citée : un `Seq Scan` / `SCAN TABLE` qui devient un `Index Scan` / `SEARCH … USING INDEX`.

## COM-18 · Jointures toujours faites pour des filtres optionnels · I/O, CPU · élevé · detect.py : non (à chercher dans le SQL dynamique)
- **Chercher** : du SQL construit selon les paramètres (MyBatis `<if>`, `<where>`, query builders, `if (x) query.join(...)`) où les `JOIN` sont inconditionnels alors que les colonnes des tables jointes ne servent que dans un filtre conditionnel.
- **Pourquoi** : sans filtre, la requête joint quand même toutes les tables, puis dédoublonne (`DISTINCT`) ; la liste la plus appelée (sans filtre) paie le coût maximal.
- **Corriger** : rendre chaque jointure conditionnelle comme son filtre, ou remplacer jointure + `DISTINCT` par un `EXISTS` dans le `<if>`. Comparer les résultats par instantanés (doublons, ordre).
- **Mesurer** : la requête sans filtre, avant/après (spring : −55 % de CPU à elle seule).

## COM-19 · Pagination sans ordre : `LIMIT` sans `ORDER BY` · correction, garde-fou de COM-17 · faible · detect.py : oui (SQL lu, `.limit()` Python et JS)
- **Confirmer** : la requête renvoie plusieurs lignes, sans tri qui les départage (y compris dans une variable de requête construite plus haut, ou sur une ligne de continuation). `LIMIT 1` sur une clé unique n'est pas concerné (déjà exclu par le script).
- **Pourquoi** : ce n'est pas un gaspillage, c'est un **résultat qui dépend du plan d'exécution** : pages qui se chevauchent ou sautent des lignes, et qui changent dès qu'on ajoute un index (spring : `/articles/feed` renvoyait d'autres articles après la migration d'index).
- **Corriger** : ajouter l'`ORDER BY` voulu par la spécification, avec une colonne unique en dernier pour départager (`created_at DESC, id`). Ça change le résultat : c'est une question de l'étape 5 (« corriger change le résultat : il devient juste »).
- **Mesurer** : instantanés avant/après ; le tri doit pouvoir utiliser un index (COM-17).

---

## Mesurer, quel que soit le langage

- **I/O** : compter les appels (requêtes SQL loguées, appels HTTP interceptés). « N+1 → 2 requêtes » est la preuve la plus parlante.
- **CPU et mémoire** : micro-benchmark avant/après sur une entrée réaliste, avec un échauffement et plusieurs itérations. Les outils de chaque langage sont dans sa fiche.
- **Énergie** (optionnel, Linux) : `perf stat -e power/energy-pkg/ <commande>` (Intel RAPL), Scaphandre, PowerJoular, CodeCarbon (Python). À entrée constante, l'énergie suit le temps CPU et les allocations : ne pas inventer de conversion en Wh ou en gCO₂ sans mesure.
