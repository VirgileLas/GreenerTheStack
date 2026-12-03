# JavaScript / TypeScript (JS)

**Faiblesses majeures de la stack** :
- l'asynchrone mal orchestré : `await` séquentiels, `forEach(async)` ;
- le blocage de la boucle d'événements par des I/O synchrones côté serveur ;
- les copies d'objets et de tableaux à chaque itération (spread) ;
- côté front : polling, bundles lourds, ressources non libérées.

Tests : `npm test`. Mesure : `performance.now()` autour du code avec échauffement, `tinybench` ou `mitata` pour un micro-benchmark, `node --cpu-prof` ou `--heap-prof`, `process.memoryUsage()`. Front : onglets Performance et Network des DevTools, Lighthouse. Requêtes : log de l'ORM (`prisma` avec `log: ['query']`, `mongoose.set('debug', true)`).

Remarque : la concaténation de chaînes en boucle est **peu coûteuse** dans les moteurs JS modernes (cordes V8). Ce n'est pas une règle ici.

---

## JS-01 · `await` séquentiel dans une boucle · réseau, temps · élevé · detect.py : oui
- **Confirmer** : les itérations sont **indépendantes**, c'est-à-dire que l'appel n de dépend pas du résultat de l'appel n−1. ESLint : `no-await-in-loop`.
- **Pourquoi** : les latences s'additionnent. Et si l'appel est une requête BDD, c'est aussi un N+1 (COM-02).
- **Corriger** : d'abord regrouper en un seul appel (COM-01, COM-02 : `$in`, `bulkWrite`, `createMany`). Sinon, paralléliser avec une limite :
  ```ts
  // avant
  for (const id of ids) results.push(await fetchItem(id));
  // après : concurrence bornée par lots
  for (let i = 0; i < ids.length; i += 10)
    results.push(...await Promise.all(ids.slice(i, i + 10).map(fetchItem)));
  ```
- **Ne pas corriger si** : l'ordre ou la dépendance entre appels est voulu (pagination par curseur, limite de débit imposée), ou si c'est un `for await` sur un flux.

## JS-02 · `forEach(async …)` · réseau, CPU · élevé · detect.py : oui
- **Pourquoi** : `forEach` n'attend pas les promesses. Tous les appels partent en même temps, sans limite, les erreurs ne sont pas propagées, et la fonction rend la main avant la fin.
- **Corriger** : `for (const x of xs) await f(x);` si l'ordre compte ; sinon `await Promise.all(xs.map(f))`, par lots si le volume est important (voir JS-01).

## JS-03 · Recherche linéaire dans une boucle (`includes`, `indexOf`, `find`, `filter`) · CPU · élevé · detect.py : oui (si la variable est déclarée comme tableau)
- **Pourquoi** : O(n) par appel, donc O(n·m) au total. `a.filter(x => b.includes(x))` est le cas typique.
- **Corriger** :
  ```ts
  const known = new Set(b);
  const common = a.filter(x => known.has(x));
  const byId = new Map(users.map(u => [u.id, u]));   // au lieu de users.find(u => u.id === id) dans une boucle
  ```

## JS-04 · Copie profonde par `JSON.parse(JSON.stringify(x))` · CPU, mémoire · moyen · detect.py : oui
- **Pourquoi** : sérialise puis reparse tout l'objet, soit deux copies complètes. Les `Date`, `Map`, `undefined`, etc. sont perdus.
- **Corriger** : d'abord se demander si la copie est nécessaire. Ne pas muter : copie superficielle ciblée `{ ...obj, champ: nouvelleValeur }`. `structuredClone` corrige les types, mais n'est pas toujours plus rapide : mesurer.

## JS-05 · I/O synchrones (`readFileSync`, `execSync`…) côté serveur · temps, CPU · moyen · detect.py : oui
- **Confirmer** : l'appel est dans un handler de requête, un job ou une boucle. Pas au démarrage ni dans une CLI.
- **Pourquoi** : bloque la boucle d'événements. Toutes les requêtes en cours attendent.
- **Corriger** : `fs/promises` (`await readFile(...)`), `child_process.execFile` en asynchrone. Mettre en cache le contenu lu s'il ne change pas.
- **Ne pas corriger si** : c'est un script CLI ou du code d'initialisation exécuté une fois.

## JS-06 · Copie de l'accumulateur à chaque itération (spread, `concat`) · CPU, mémoire · élevé · detect.py : oui
- **Pourquoi** : `{...acc, [k]: v}` dans un `reduce`, ou `arr = [...arr, x]` dans une boucle, recopie tout à chaque tour : O(n²).
- **Corriger** :
  ```ts
  // avant
  const byId = list.reduce((acc, x) => ({ ...acc, [x.id]: x }), {});
  // après
  const byId = Object.fromEntries(list.map(x => [x.id, x]));   // ou new Map(...)
  // boucle : arr.push(x) au lieu de arr = [...arr, x]
  ```
- **Ne pas corriger si** : l'immutabilité est requise (état React ou Redux). Construire alors le nouvel objet **une fois**, hors de la boucle.

## JS-07 · `new RegExp(...)` dans une boucle · CPU · moyen · detect.py : oui
- **Corriger** : construire la regex une fois hors de la boucle. Un littéral `/…/` dans le corps est compilé une seule fois par le moteur.

## JS-08 · Polling par `setInterval` · réseau, CPU, batterie · moyen · detect.py : oui
- **Confirmer** : l'intervalle déclenche des requêtes réseau ou un travail lourd. Une horloge d'affichage ne pose pas de problème.
- **Corriger** : un push serveur (SSE, WebSocket). À défaut : un intervalle adapté au besoin, pas de sondage quand l'onglet est caché (`document.visibilityState`), un backoff si rien ne change, et `clearInterval` à la destruction du composant.

## JS-09 · Import complet de `lodash` ou `moment` · réseau (bundle), CPU (parsing) · moyen · detect.py : oui
- **Corriger** : l'API native (`Array.prototype.*`, `structuredClone`, `Intl.DateTimeFormat`), des imports ciblés (`lodash-es/debounce`), ou une bibliothèque de dates légère (`date-fns`, `dayjs`).

## JS-10 · Écouteurs, timers et abonnements non libérés · mémoire, CPU · moyen · detect.py : non
- **Chercher** : `addEventListener`, `setInterval`, `subscribe(...)` (RxJS), `on(...)` (EventEmitter) sans le retrait correspondant à la destruction du composant, du module ou de la connexion.
- **Corriger** : la fonction de nettoyage de `useEffect`, `ngOnDestroy` / `takeUntilDestroyed`, `AbortController` pour les écouteurs, `removeListener`.

## JS-11 · Re-rendus inutiles (front) · CPU · moyen · detect.py : non
- **Chercher** : `useEffect` sans tableau de dépendances, qui s'exécute à chaque rendu ; objets ou fonctions recréés à chaque rendu et passés à des enfants mémoïsés ; calculs lourds dans le rendu sans `useMemo` ; listes sans `key` stable.
- **Corriger** : corriger les dépendances, `useMemo` ou `useCallback` là où un profil montre un coût, `key` stable. Angular : `ChangeDetectionStrategy.OnPush` et signals.

## JS-12 · N+1 avec un ORM JS (Mongoose, Prisma, TypeORM, Sequelize) · I/O · élevé · detect.py : oui (COM-02)
- **Corriger** : Mongoose `find({ _id: { $in: ids } })`, `populate`, `bulkWrite` pour les mises à jour en boucle ; Prisma `include`, `findMany({ where: { id: { in: ids } } })`, `createMany`, `$transaction([...])` ; TypeORM `relations` ou `leftJoinAndSelect`.
