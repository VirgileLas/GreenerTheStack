# Python (PY)

**Faiblesses majeures de la stack** :
- l'interpréteur rend chaque itération Python coûteuse : boucles sur des données numériques au lieu d'opérations vectorisées, pandas ligne à ligne ;
- les mauvaises structures de données : `list` au lieu de `set` ou `deque` ;
- les ORM (Django, SQLAlchemy) en N+1 ;
- les connexions HTTP non réutilisées.

Tests : `pytest`, ou `python -m unittest`. Mesure : `python -m timeit -s "setup" "code"`, `pyperf` pour des résultats stables, `tracemalloc` ou `memray` pour la mémoire, `cProfile` pour trouver les chemins chauds. Requêtes Django : `django.db.connection.queries` ou `assertNumQueries`.

---

## PY-01 · Concaténation de `str` dans une boucle · CPU, mémoire · moyen · detect.py : oui
- **Pourquoi** : `str` est immuable. CPython optimise parfois `s += t` sur place, mais pas sur un attribut (`self.s += …`), pas quand d'autres références existent, et pas sur PyPy. Le comportement quadratique reste possible.
- **Corriger** :
  ```python
  # avant
  out = ""
  for r in rows:
      out += f"{r.id};"
  # après
  out = "".join(f"{r.id};" for r in rows)
  # ou, si la boucle est complexe : parts.append(...) puis "".join(parts)
  ```

## PY-02 · Test d'appartenance (`in`) sur une liste dans une boucle · CPU · élevé · detect.py : oui (si la variable est déclarée comme liste)
- **Pourquoi** : `x in liste` est en O(n). Dans une boucle, le tout devient O(n·m).
- **Corriger** : `vus = set(liste)` une fois avant la boucle (O(1) en moyenne), ou un `dict` pour retrouver un élément par clé.
- **Ne pas corriger si** : les éléments ne sont pas hachables, ou la liste fait moins d'une dizaine d'éléments.

## PY-03 · pandas ligne à ligne (`iterrows`, `itertuples`, `apply(axis=1)`) · CPU · élevé · detect.py : oui
- **Pourquoi** : `iterrows` crée une `Series` par ligne. `apply(axis=1)` est une boucle Python déguisée. On perd 10 à 1000 fois sur les opérations vectorisées.
- **Corriger** :
  ```python
  # avant
  df["ttc"] = df.apply(lambda r: r["ht"] * (1 + r["tva"]), axis=1)
  # après
  df["ttc"] = df["ht"] * (1 + df["tva"])
  # conditions : np.where / np.select ; correspondances : merge / map
  ```
- **Ne pas corriger si** : la logique par ligne n'est pas vectorisable (appel externe par ligne, mais voir alors COM-01). `itertuples` reste préférable à `iterrows`.

## PY-04 · `pd.concat` / `np.append` dans une boucle · CPU, mémoire · élevé · detect.py : oui
- **Pourquoi** : chaque appel recopie tout le tableau accumulé : O(n²).
- **Corriger** : accumuler dans une liste Python, puis un seul `pd.concat(frames)` ou `np.array(lignes)` après la boucle.

## PY-05 · Liste construite pour une agrégation · mémoire · faible (moyen pour `any`/`all`) · detect.py : oui
- **Pourquoi** : `sum([x for x in …])` matérialise une liste inutile. `any([…])` et `all([…])` évaluent tout et perdent le court-circuit.
- **Corriger** : un générateur, `sum(x for x in …)`, `any(cond(x) for x in …)`.

## PY-06 · Log formaté par f-string · CPU · faible · detect.py : oui
- **Pourquoi** : la f-string est évaluée même si le niveau est désactivé (pylint W1203).
- **Corriger** : `logger.debug("commande %s traitée", order_id)`.

## PY-07 · File gérée avec une `list` (`pop(0)`, `insert(0, …)`) · CPU · moyen · detect.py : oui
- **Pourquoi** : décaler tous les éléments coûte O(n) par opération.
- **Corriger** : `collections.deque` avec `popleft()` et `appendleft()` en O(1).

## PY-08 · `count()` pour tester l'existence, `len(queryset)` · I/O · moyen · detect.py : oui
- **Pourquoi** : `qs.count() > 0` compte toutes les lignes. `len(qs)` charge toutes les lignes en mémoire.
- **Corriger** : `qs.exists()` ; `qs.count()` au lieu de `len(qs)` quand on ne veut que le nombre.

## PY-09 · `deepcopy` dans une boucle · CPU, mémoire · moyen · detect.py : oui
- **Corriger** : copier seulement ce qui est modifié (`dict(d)`, `list(l)`, `copy.copy`), ou ne pas muter et construire un nouvel objet ciblé.

## PY-10 · `re.compile` dans une boucle · CPU · faible · detect.py : oui
- **Pourquoi** : le module `re` garde en cache jusqu'à 512 motifs, donc le surcoût est faible. Il existe quand même (lookup du cache, débordement du cache avec beaucoup de motifs).
- **Corriger** : une constante de module, `MOTIF = re.compile(...)`. C'est surtout une correction de clarté.

## PY-11 · `requests.get/post` sans `Session` · réseau · moyen · detect.py : oui
- **Confirmer** : plusieurs appels vers le même hôte au fil de l'exécution.
- **Pourquoi** : chaque appel ouvre une nouvelle connexion TCP et TLS. Une `Session` réutilise les connexions (pool urllib3).
- **Corriger** : une `requests.Session()` (ou un `httpx.Client()`) partagée, avec un `timeout` explicite.

## PY-12 · `liste = liste + [x]` dans une boucle · CPU, mémoire · élevé · detect.py : oui
- **Pourquoi** : une nouvelle liste est créée et recopiée à chaque tour : O(n²).
- **Corriger** : `liste.append(x)`, ou `liste.extend(...)`.

## PY-13 · Boucle Python sur des données numériques · CPU · élevé · detect.py : non
- **Chercher** : `for i in range(len(a)): c[i] = a[i] * b[i]`, ou des agrégats calculés à la main sur de grands tableaux.
- **Corriger** : numpy vectorisé (`c = a * b`, `np.sum`, `np.where`), ou les fonctions natives (`sum`, `max`, `sorted` avec `key`).

## PY-14 · N+1 Django / SQLAlchemy · I/O · élevé · detect.py : oui (COM-02, chargement paresseux : COM-15)
- **Chercher** : l'accès à `obj.relation` dans une boucle sur un queryset.
- **Chercher aussi** : un sérialiseur `many=True` (marshmallow, DRF) dont les champs lisent des relations ou des `@property` à requête : la boucle est dans le framework (chaîne « implicite : sérialiseur »).
- **Corriger** : Django `select_related("fk")` (jointure) ou `prefetch_related("m2m")` (2 requêtes) ; SQLAlchemy `joinedload` ou `selectinload`. Écritures : `bulk_create`, `bulk_update`, `executemany`. Compteurs et drapeaux par élément (`favoritesCount`, `following`) : une requête groupée `IN (ids)` posée sur les instances avant le dump.
- **Piège** : une collection sans `order_by` n'a pas d'ordre garanti ; `selectinload` peut rendre les mêmes éléments dans un autre ordre que le chargement paresseux. Comparer par instantanés (ensembles) et signaler l'écart.

## PY-15 · Lecture complète d'un fichier (`read()`, `readlines()`) · mémoire · moyen · detect.py : oui (COM-07)
- **Corriger** : itérer sur l'objet fichier (`for line in f:`) ; `csv.reader(f)` en flux ; `pd.read_csv(..., chunksize=…)` pour les gros CSV.
