# C# / .NET (CS)

**Faiblesses majeures de la stack** :
- les allocations cachées : chaînes immuables, boxing, LINQ dans les chemins chauds ;
- les requêtes Entity Framework mal formées : N+1, matérialisation trop tôt, suivi des modifications inutile ;
- les mauvais usages d'`async` et de `HttpClient`.

Les analyseurs Roslyn (`CA18xx` performance, `CA2254`…) couvrent une partie de ces règles. Si le projet les active, croiser leurs avertissements avec les constats.

Tests : `dotnet test`. Mesure : BenchmarkDotNet avec `[MemoryDiagnoser]`. En rapide : `Stopwatch` + `GC.GetAllocatedBytesForCurrentThread()` avant/après, sur une entrée réaliste.

---

## CS-01 · Concaténation de chaînes dans une boucle · CPU, mémoire · élevé · detect.py : oui
- **Confirmer** : la variable est une `string` et la boucle peut faire plus de quelques itérations.
- **Pourquoi** : `string` est immuable. Chaque `+=` alloue une nouvelle chaîne et recopie tout : O(n²) octets copiés et une forte pression sur le GC.
- **Corriger** :
  ```csharp
  // avant
  string csv = "";
  foreach (var r in rows) csv += r.Id + ";";
  // après
  var sb = new StringBuilder();
  foreach (var r in rows) sb.Append(r.Id).Append(';');
  string csv = sb.ToString();
  // ou, plus simple quand c'est une simple jointure
  string csv = string.Join(";", rows.Select(r => r.Id));
  ```
- **Ne pas corriger si** : la concaténation porte sur un nombre fixe et petit d'éléments (le compilateur génère un seul `string.Concat`), ou si ce sont des constantes.

## CS-02 · `new HttpClient()` par appel · réseau, mémoire · élevé · detect.py : oui
- **Confirmer** : l'instanciation est dans une méthode appelée plusieurs fois, ou dans un `using`. Pas en champ statique ou singleton.
- **Pourquoi** : chaque instance ouvre ses propres connexions, qui restent en `TIME_WAIT` après `Dispose`. Résultat : épuisement des sockets, nouvelles poignées de main TCP et TLS, pas de réutilisation des connexions.
- **Corriger** : `IHttpClientFactory` (`services.AddHttpClient<MyClient>()`), ou un `HttpClient` statique avec `SocketsHttpHandler { PooledConnectionLifetime = TimeSpan.FromMinutes(2) }` pour suivre les changements DNS.

## CS-03 · `.Count() > 0` au lieu de `.Any()` · CPU, I/O · moyen · detect.py : oui
- **Pourquoi** : `Count()` parcourt toute la séquence, ou génère `SELECT COUNT(*)` en EF. `Any()` s'arrête au premier élément (`EXISTS` en SQL). Analyseurs CA1827 et CA1829.
- **Corriger** : `.Any()` pour un `IEnumerable` ou un `IQueryable` ; la propriété `.Count` (ou `.Length`) pour une `List<T>` ou un tableau.

## CS-04 · Async bloqué (`.Result`, `.Wait()`, `GetAwaiter().GetResult()`) · CPU, threads · moyen · detect.py : oui
- **Confirmer** : `.Result` porte bien sur une `Task`, pas sur une propriété métier nommée `Result`.
- **Pourquoi** : un thread du pool est bloqué pendant l'I/O. Sous charge, le pool est saturé et ASP.NET injecte des threads ; avec un contexte de synchronisation, risque d'interblocage.
- **Corriger** : `async`/`await` de bout en bout. Rendre la méthode appelante `async Task`.
- **Ne pas corriger si** : c'est un `Main` synchrone legacy ou un test. Le signaler sans le modifier.

## CS-05 · `Regex` construite dans une boucle · CPU · moyen · detect.py : oui
- **Pourquoi** : `new Regex(...)` reparse le motif à chaque fois. Les méthodes statiques `Regex.IsMatch(...)` utilisent un petit cache (15 motifs par défaut) qui déborde vite.
- **Corriger** :
  ```csharp
  private static readonly Regex Code = new(@"^[A-Z]{3}\d+$", RegexOptions.Compiled);
  // .NET 7+ : générateur de source, zéro coût d'initialisation
  [GeneratedRegex(@"^[A-Z]{3}\d+$")] private static partial Regex Code();
  ```

## CS-06 · Matérialisation prématurée (`ToList()` / `AsEnumerable()` avant le filtre) · I/O, mémoire · moyen à élevé · detect.py : oui
- **Confirmer** : sur un `IQueryable` (EF), un `ToList()` ou un `AsEnumerable()` placé **avant** `Where`, `Select`, `OrderBy` ou `Take` charge toute la table en mémoire puis filtre côté client. Sur une liste en mémoire, l'enjeu se limite à une copie inutile.
- **Corriger** : filtrer, projeter et paginer **avant** de matérialiser :
  ```csharp
  // avant : charge toute la table
  var actifs = db.Users.ToList().Where(u => u.Active).Take(20);
  // après : WHERE + TOP 20 en SQL
  var actifs = db.Users.Where(u => u.Active).Take(20).ToList();
  ```

## CS-07 · Recherche linéaire dans une boucle · CPU · élevé · detect.py : oui (si la variable est déclarée comme liste ou tableau)
- **Pourquoi** : `List<T>.Contains`, `IndexOf` et `FirstOrDefault(x => …)` sont en O(n). Dans une boucle, le tout devient O(n·m).
- **Corriger** : `HashSet<T>` pour l'appartenance, `Dictionary<TKey,T>` (ou `ToDictionary`, `ToLookup`) pour retrouver un élément par clé, construits une fois avant la boucle.
- **Ne pas corriger si** : l'expression est dans une requête EF (`ids.Contains(x.Id)` est traduit en `IN (...)` SQL), ou la collection est minuscule.

## CS-08 · Exceptions utilisées pour le contrôle de flux · CPU · moyen · detect.py : oui
- **Pourquoi** : lever une exception capture la pile, ce qui coûte des microsecondes. C'est des milliers de fois plus lent qu'un test.
- **Corriger** : `int.TryParse`, `DateTime.TryParse`, `dict.TryGetValue`, `Enum.TryParse`, et des tests préalables.

## CS-09 · Collections non génériques (`ArrayList`, `Hashtable`) · CPU, mémoire · moyen · detect.py : oui
- **Pourquoi** : chaque type valeur stocké est emballé (boxing) dans un objet du tas, puis déballé à la lecture.
- **Corriger** : `List<T>` et `Dictionary<TKey,TValue>`.

## CS-10 · Log avec chaîne interpolée · CPU, mémoire · faible · detect.py : oui
- **Pourquoi** : `$"..."` est formaté même si le niveau de log est désactivé, et casse le log structuré (analyseur CA2254).
- **Corriger** : `_logger.LogDebug("Commande {OrderId} traitée", id);`. Dans un chemin chaud : `LoggerMessage` en génération de source (`[LoggerMessage]`).

## CS-11 · `GC.Collect()` explicite · CPU · moyen · detect.py : oui
- **Pourquoi** : force une collection complète et bloquante, et perturbe les heuristiques du GC.
- **Corriger** : le supprimer. Si la mémoire pose problème, chercher la rétention (CS-13, COM-07) plutôt que forcer le GC.

## CS-12 · Requêtes EF en lecture sans `AsNoTracking()` · CPU, mémoire · moyen · detect.py : non
- **Chercher** : des requêtes dont le résultat n'est pas modifié puis sauvegardé (API GET, rapports).
- **Corriger** : `.AsNoTracking()`, ou `UseQueryTrackingBehavior(NoTracking)` par défaut sur un contexte en lecture seule. Mieux encore, projeter dans un DTO avec `Select(...)` (COM-06).

## CS-13 · Énumération multiple d'un `IEnumerable` · CPU, I/O · moyen à élevé · detect.py : non
- **Chercher** : un `IEnumerable<T>` (requête LINQ différée, `yield`) parcouru plusieurs fois : `Count()` puis `foreach`, ou deux `foreach`. Chaque parcours réexécute la requête, y compris la requête SQL. Analyseur CA1851.
- **Corriger** : matérialiser une fois (`var list = query.ToList();`) puis réutiliser.

## CS-14 · N+1 Entity Framework (chargement paresseux en boucle) · I/O · élevé · detect.py : oui (COM-15, propriétés `virtual`)
- **Chercher** : l'accès à une propriété de navigation (`order.Customer.Name`) dans une boucle, avec les proxies de lazy loading activés ; ou un `FirstOrDefault` ou `Find` par élément.
- **Corriger** : `.Include(o => o.Customer)`, une projection `Select` qui joint, ou `AsSplitQuery()` si plusieurs collections sont incluses (évite l'explosion cartésienne).
