# Java (JAVA)

**Faiblesses majeures de la stack** :
- l'ORM (JPA/Hibernate) : N+1, `EAGER`, `findAll()` filtré en mémoire ;
- les objets coûteux recréés à chaque appel (ObjectMapper, clients HTTP, formateurs) ;
- l'autoboxing et les regex implicites de l'API `String`.

Tests : `mvn test` ou `./gradlew test`. Mesure : JMH (`@Benchmark`, `@Warmup`). En rapide : `System.nanoTime()` après échauffement. Mémoire : `-Xlog:gc` ou JFR (`-XX:StartFlightRecording`). Requêtes : `spring.jpa.show-sql=true` et `hibernate.generate_statistics=true`.

---

## JAVA-01 · Concaténation de chaînes dans une boucle · CPU, mémoire · élevé · detect.py : oui
- **Pourquoi** : `s += x` crée une nouvelle `String` et recopie tout à chaque tour : O(n²). Le compilateur optimise une instruction isolée, pas la boucle.
- **Corriger** :
  ```java
  // avant
  String out = "";
  for (Item i : items) out += i.getName() + ",";
  // après
  StringBuilder sb = new StringBuilder();
  for (Item i : items) sb.append(i.getName()).append(',');
  String out = sb.toString();
  // ou
  String out = items.stream().map(Item::getName).collect(Collectors.joining(","));
  ```

## JAVA-02 · Regex recompilée dans une boucle · CPU · moyen · detect.py : oui
- **Pourquoi** : `String.matches`, `replaceAll`, `replaceFirst` et `Pattern.compile` compilent le motif à chaque appel. `split` aussi, sauf pour un séparateur d'un seul caractère non spécial (chemin rapide sans regex).
- **Corriger** : `private static final Pattern P = Pattern.compile("…");` puis `P.matcher(s).matches()`. Utiliser `String.replace(CharSequence, CharSequence)` quand aucune regex n'est nécessaire.
- **Ne pas corriger si** : c'est un `split(",")` sur un seul caractère simple.

## JAVA-03 · Autoboxing dans un accumulateur · CPU, mémoire · moyen · detect.py : oui
- **Pourquoi** : `Long total = 0L; for (...) total += x;` crée un objet `Long` à chaque itération.
- **Corriger** : un type primitif (`long total = 0;`), `mapToLong(...).sum()`, et des collections primitives si le volume est important.

## JAVA-04 · Collections synchronisées héritées (`Vector`, `Hashtable`, `StringBuffer`) · CPU · faible · detect.py : oui
- **Pourquoi** : un verrou à chaque opération, inutile hors partage entre threads.
- **Corriger** : `ArrayList`, `HashMap`, `StringBuilder`. `ConcurrentHashMap` si la collection est vraiment partagée.

## JAVA-05 · I/O non bufferisées · I/O · moyen · detect.py : oui
- **Confirmer** : un `FileInputStream`, `FileReader`… lu ou écrit par petits morceaux (`read()` octet par octet, `write` ligne par ligne) sans `Buffered*`.
- **Pourquoi** : un appel système par opération.
- **Corriger** : `Files.newBufferedReader(path)`, `Files.newBufferedWriter(path)`, `new BufferedInputStream(...)`, ou `Files.lines(path)` pour itérer en flux.
- **Ne pas corriger si** : la lecture se fait déjà par grands blocs (`read(byte[8192])`).

## JAVA-06 · Recherche linéaire ou `remove(0)` dans une boucle · CPU · élevé · detect.py : oui (si la variable est déclarée comme liste)
- **Pourquoi** : `ArrayList.contains` et `indexOf` sont en O(n). `remove(0)` décale tout le tableau.
- **Corriger** : `HashSet` ou `HashMap` construits avant la boucle ; `ArrayDeque` pour une file (`poll()`).

## JAVA-07 · Objet coûteux recréé à chaque appel · CPU, mémoire · moyen · detect.py : oui
- **Confirmer** : la création est dans une méthode appelée souvent, pas dans un champ `static final` ni dans un bean singleton.
- **Pourquoi** : `ObjectMapper`, `JAXBContext`, `HttpClient` et `RestTemplate` sont chers à construire (introspection, pools), et tous sont thread-safe une fois configurés.
- **Corriger** : `private static final ObjectMapper MAPPER = new ObjectMapper();` ou une injection Spring. Remplacer `SimpleDateFormat`, qui n'est pas thread-safe, par `DateTimeFormatter` en `static final`, immuable.

## JAVA-08 · Log construit par concaténation · CPU, mémoire · faible · detect.py : oui
- **Pourquoi** : la chaîne est construite même si le niveau est désactivé.
- **Corriger** : les paramètres SLF4J : `log.debug("Commande {} traitée en {} ms", id, ms);`.

## JAVA-09 · `FetchType.EAGER` · I/O, mémoire · élevé · detect.py : oui
- **Pourquoi** : la relation est chargée à chaque lecture de l'entité, même quand elle ne sert pas. Sur une collection, cela produit des N+1 ou un produit cartésien. Note : `@ManyToOne` et `@OneToOne` sont `EAGER` par défaut en JPA.
- **Corriger** : `fetch = FetchType.LAZY`, puis un chargement explicite là où c'est utile (`JOIN FETCH`, `@EntityGraph`).

## JAVA-10 · `findAll()` puis filtrage ou pagination en mémoire · I/O, mémoire · élevé · detect.py : oui
- **Confirmer** : le résultat de `findAll()` est filtré, trié, compté ou tronqué en Java.
- **Corriger** : une requête dérivée (`findByStatus`), `@Query` avec `WHERE`, `Pageable`, ou `countBy…` / `existsBy…`.
- **Ne pas corriger si** : la table est une petite référence mise en cache.

## JAVA-11 · `System.gc()` · CPU · moyen · detect.py : oui
- **Corriger** : le supprimer et chercher la vraie cause de la rétention mémoire.

## JAVA-12 · N+1 JPA par chargement paresseux en boucle · I/O · élevé · detect.py : oui (COM-15, getters des relations)
- **Chercher** : `for (Order o : orders) o.getLines().size()`, ou l'accès à une relation `LAZY` par élément.
- **Corriger** : `@Query("select o from Order o join fetch o.lines where …")`, `@EntityGraph(attributePaths = "lines")`, ou `@BatchSize(size = 50)` / `hibernate.default_batch_fetch_size`.

## JAVA-13 · Stream ou recherche refaits sur la même collection dans une boucle · CPU · moyen · detect.py : non
- **Chercher** : `for (A a : as) bs.stream().filter(b -> b.id == a.bId).findFirst()`.
- **Corriger** : indexer une fois (`Map<Id, B> byId = bs.stream().collect(toMap(B::getId, b -> b))`). Voir COM-13.
