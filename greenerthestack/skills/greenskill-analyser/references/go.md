# Règles Go (GO)

Les règles communes (`commun.md`) s'appliquent : `detect.py` en cherche les équivalents Go (COM-01 `http.Get` / `client.Do(req)`, COM-02 `database/sql`, sqlx, GORM, mgo et mongo-driver, COM-03 `time.Sleep`, COM-04 `os.Open`, COM-05 logs, COM-07 `io.ReadAll`). Format : **Confirmer** · **Pourquoi** · **Corriger** · **Ne pas corriger si**.

**Tests et mesure** : `go test ./...` ; micro-benchmark `go test -bench . -benchmem -count 5` (comparer `ns/op`, `B/op`, `allocs/op` avec `benchstat`) ; profil `go test -cpuprofile` ou `net/http/pprof` en charge.

**Limites du script en Go** : les points d'entrée reconnus sont les routes déclarées par un appel (gin, echo, chi, `HandleFunc`, gorilla `Methods("GET").Path("/x")`). Avec go-kit, la route pointe vers un endpoint rangé dans un champ de structure (`e.ListEndpoint`) : la chaîne s'arrête au service, le point d'entrée est à retrouver en lisant `transport.go` et `endpoints.go`. Les interfaces ne sont pas résolues (appel par nom).

---

## GO-01 · Concaténation de chaînes en boucle · CPU, mémoire · élevé · detect.py : oui
- **Confirmer** : la variable est une `string` et la boucle n'est pas bornée à quelques tours.
- **Pourquoi** : une chaîne est immuable ; chaque `+=` recopie tout : O(n²).
- **Corriger** : `strings.Builder` (avec `Grow` si la taille est connue), `strings.Join`, ou `bytes.Buffer`.
- **Ne pas corriger si** : la boucle fait quelques tours (construction d'une clause SQL sur 1 à 3 filtres) : le gain est nul ; le dire.

## GO-02 · `regexp.MustCompile` dans une fonction · CPU · moyen · detect.py : oui (`:=` : seulement dans une fonction)
- **Confirmer** : le motif est constant et la fonction est appelée souvent (par requête, par élément).
- **Corriger** : une variable de paquet, `var reX = regexp.MustCompile(...)` ; un `*regexp.Regexp` est sûr en concurrence.

## GO-03 · `http.Client` ou `http.Transport` créé à chaque appel · réseau, CPU · élevé · detect.py : oui
- **Confirmer** : la création est dans une fonction appelée par requête ou par élément.
- **Pourquoi** : un nouveau `Transport` n'a pas de pool : nouvelle connexion TCP et poignée de main TLS à chaque fois, et les connexions inactives s'accumulent.
- **Corriger** : un client partagé (variable de paquet ou injecté), avec un `Timeout`. `http.DefaultClient` réutilise ses connexions mais n'a pas de délai.
- **Piège** : sans `io.Copy(io.Discard, resp.Body)` puis `resp.Body.Close()`, la connexion n'est pas rendue au pool : même effet.

## GO-04 · `append` sans capacité quand la taille est connue · mémoire, CPU · faible · detect.py : non (trop fréquent pour être listé)
- **Chercher** : dans une boucle `for … range coll` qui produit un élément par tour, une tranche créée vide (`var x []T`, `make([]T, 0)`) puis `x = append(x, …)`, sur un chemin chaud et une grosse collection.
- **Corriger** : `x := make([]T, 0, len(coll))`.
- **Ne pas corriger si** : la collection est petite, ou le nombre d'éléments produits est très inférieur à `len(coll)` (filtre sélectif).

## GO-05 · `defer` dans une boucle · mémoire, descripteurs · moyen · detect.py : oui
- **Confirmer** : le `defer` libère une ressource ouverte à chaque tour (`f.Close()`, `rows.Close()`, `mu.Unlock()`).
- **Pourquoi** : les `defer` ne s'exécutent qu'à la sortie de la **fonction** : toutes les ressources restent ouvertes jusqu'à la fin de la boucle (fichiers, connexions du pool).
- **Corriger** : extraire le corps de la boucle dans une fonction, ou fermer explicitement en fin de tour.

## GO-06 · `rows` jamais fermé après `Query` · connexions BDD · élevé · detect.py : oui (absence de `rows.Close()` dans le fichier)
- **Confirmer** : aucun `defer rows.Close()` après le contrôle d'erreur, et la boucle `rows.Next()` peut sortir avant la fin (`return`, `break`) ; vérifier aussi `rows.Err()`.
- **Pourquoi** : la connexion n'est rendue au pool qu'à la fermeture : sous charge, le pool s'épuise et les requêtes attendent (latence, puis délais dépassés).
- **Corriger** : `defer rows.Close()` juste après `if err != nil`.

## GO-07 · Goroutine lancée par élément, sans limite · CPU, mémoire, connexions · élevé · detect.py : oui (`go` dans une boucle)
- **Confirmer** : la boucle parcourt une collection non bornée et chaque goroutine fait une I/O (HTTP, BDD).
- **Pourquoi** : N connexions simultanées vers la même cible : pool BDD saturé, limite de débit de l'API dépassée, pic mémoire.
- **Corriger** : d'abord regrouper l'I/O (COM-01, COM-02) ; sinon `errgroup.Group` avec `SetLimit(n)`, ou un sémaphore (canal tamponné) ; un pool de workers pour un flux continu.
- **Ne pas corriger si** : la collection est bornée et petite (2 à 5 appels indépendants : c'est la bonne façon de paralléliser).

## GO-08 · Sérialisation ou formatage dans une boucle chaude · CPU, allocations · moyen · detect.py : oui
- **Confirmer** : `json.Marshal` / `fmt.Sprintf` dans une boucle longue ou très fréquente, sur un chemin chaud (pas une boucle de construction ponctuelle).
- **Corriger** : un seul `json.NewEncoder(w).Encode(liste)` au lieu d'un `Marshal` par élément ; `strconv.Itoa` / `strconv.AppendInt` au lieu de `fmt.Sprintf("%d")` ; un `[]byte` réutilisé.

## GO-09 · Toute la table chargée puis paginée en mémoire · I/O, mémoire · élevé · detect.py : non
- **Chercher** : un `Select` / `Find(nil).All` sans `LIMIT` suivi d'un découpage en Go (`items[start:end]`, une fonction `cut` ou `paginate`).
- **Corriger** : `LIMIT ? OFFSET ?` (ou keyset) dans la requête, avec un `ORDER BY` (COM-19). Voir COM-11.
- **Piège** : `ORDER BY ?` avec un paramètre lié trie par une **constante** (la valeur du paramètre), pas par la colonne : l'ordre n'est pas appliqué. Valider le nom de colonne contre une liste blanche et l'écrire dans la requête.

## GO-10 · Pool de connexions non réglé · connexions BDD · moyen · detect.py : non
- **Chercher** : `sql.Open` sans `SetMaxOpenConns`, `SetMaxIdleConns`, `SetConnMaxLifetime` dans un service sous charge ; `sql.Open` ou `mgo.Dial` appelé par requête au lieu d'une fois au démarrage.
- **Pourquoi** : par défaut `MaxOpenConns` est illimité (la base peut refuser des connexions) et `MaxIdleConns` vaut 2 (connexions recréées sans cesse sous charge).
- **Corriger** : ouvrir une fois au démarrage ; régler le pool selon la base (`MaxIdleConns` ≈ `MaxOpenConns` pour un service très sollicité). Avec mgo, `session.Copy()` par requête puis `Close()` est la bonne pratique, pas un gaspillage.
