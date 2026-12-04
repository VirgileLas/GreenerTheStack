---
name: greenskill-flux
description: >-
  Sous-skill de greenskill-analyser, couches 2 et 3 : établit les FAITS sur les flux d'appels d'un dossier ou
  d'un projet (point d'entrée → … → boucle → appel → … → I/O, à travers les fichiers ; N+1 explicites et
  implicites : relations paresseuses, résolveurs GraphQL sans DataLoader ; raccords front → API → base entre
  services, N×M), sans rendre de verdict : le jugement est fait par greenskill-analyser. Utiliser quand
  greenskill-analyser l'appelle, ou quand l'utilisateur demande seulement de cartographier ou d'analyser les flux,
  les N+1 ou les appels entre front, API et base. Pour une analyse green complète, utiliser greenskill-analyser.
---

# greenskill-flux — couches 2 et 3 : faits sur les flux

Tu établis des **faits**, jamais de verdict. `<skill>` désigne le dossier de ce skill ; les ressources partagées sont dans `<analyser>` = `<skill>/../greenskill-analyser`. Ne modifie aucun fichier de code.

## Entrées

- **Appelé par greenskill-analyser** : `lot=<audit>/code/flux-NNN.json` (un ou plusieurs) → étape 1 ; `couche3=<audit>/code/couche3.json` en portée projet → étape 2. L'étape 3 se fait une fois par analyse : toujours, sauf si l'appel dit « étape 1 seulement » (sous-agent d'un lot).
- **Appelé directement** : crée un dossier de travail `<audit>` hors du code analysé (`mktemp -d`), puis lance la carte (`--projet` si la cible contient plusieurs paquets ou services) :
  ```bash
  python3 <analyser>/scripts/detect.py <cible> [--projet] --batch <audit>/code
  ```
  Traite les `flux-NNN.json` et `couche3.json` de `<audit>/code`.

## Ce que le script a relié, et ses limites

- **Chaînes** `FLUX-NNN` : `[points d'entrée] fichier:ligne fonction → appelé (fichier:ligne) → … [db|http] I/O`. Ce sont des boucles qui atteignent une I/O, directement ou à travers d'autres fonctions et fichiers.
- Résolution par **nom**, sans types, dans le **même paquet** et le **même langage**. Trois formes d'appel suivies : `this.x()` (même fichier), `obj.x()` (fichier dont le nom correspond au récepteur : `orderService` → `order.service.ts`), `x()`.
- `(nom ambigu)` : plusieurs fonctions portent ce nom, vérifie laquelle est appelée. `entrée non identifiée` : routeur maison ou script ; si c'est le cas de beaucoup de chaînes, note la question « où sont les points d'entrée ? ».
- **Requêtes BDD** : récepteurs usuels (`db`, `session`, `*Repository`, `prisma.x`, `*Context.Orders`…) et **modèles déclarés dans le projet** (`mongoose.model`, `sequelize.define`, `extends Model` / `BaseEntity`, Peewee, Tortoise, MongoEngine). Si la ligne Stack n'annonce aucun modèle alors que le projet utilise un ORM à modèles, cherche les N+1 en lisant.
- **N+1 implicites**, sans appel visible :
  - accès à une **relation paresseuse** (`o.customer`, `o.getCustomer()`, `o.comment_set.all()`), y compris dans une fonction appelée par élément (`[serialize(o) for o in orders]`) ;
  - **résolveur de champ GraphQL** sans DataLoader : chaîne marquée `(implicite : …)`, dont la boucle est dans le moteur GraphQL. Un résolveur racine (`Query.resolve_users`) est une fausse piste.
  - **sérialiseur appliqué à une liste** (Python : schéma marshmallow ou serializer DRF `many=True`, via `@marshal_with`, `.dump(...)` ou `X(many=True)`) : chaîne `(implicite : sérialiseur …)`, une par route, dont la boucle est dans le framework. `champs` liste chaque champ lu par élément qui atteint une I/O : relation paresseuse, ou `@property` qui en contient une, y compris dans les schémas imbriqués (`author.following`). Le rapprochement champ ↔ propriété se fait par nom : vérifie que la propriété appartient bien au modèle sérialisé. Regroupement typique : `selectinload` / `prefetch_related` pour les relations, une requête groupée `IN (ids de la page)` pour les compteurs et drapeaux calculés.
- **Raccords** `XFLUX-NNN` (couche 3), champ `kind` :
  - `http` : chaque appel HTTP client est raccordé aux routes dont le chemin **termine** l'URL (`${API}/api/orders/${id}` ↔ `GET /orders/:id`). L'URL est littérale, ou **reconstruite** depuis une expression (`endpoints.ordersUrl + "/orders/" + id`, `uri:` d'un objet d'options plus haut, littéral gabarit) avec les constantes de chaîne du projet ; une constante définie avec deux valeurs différentes n'est pas résolue. Un **hôte** connu (`http://user/…`, nom de service docker-compose ou Kubernetes) restreint aux routes du service de ce nom. Une route `PathPrefix` (`/customers/**`) accepte tout ce qui suit. Seuls les raccords où un côté boucle sont gardés : **N×M** (client en boucle et route qui boucle), **N appels**, **M I/O**.
  - `message` : chaque envoi (`convertAndSend`, `send`, `sendToQueue`, `publish`, `Publish`, `.delay`…) est raccordé aux consommateurs de la même file ou du même topic (`@RabbitListener`, `@KafkaListener`, `channel.consume`…), nom littéral ou constante ; à défaut, à la **déclaration** de la file dans un autre service (`new Queue`, `assertQueue`, `QueueDeclare`) : le consommateur est alors à trouver en lisant. Tous gardés : « N messages × M I/O par message » quand l'envoi est en boucle et que le traitement boucle.
  - Non vus : URL lue en configuration hors du code (`application.yml`, variables d'environnement), clients générés (OpenAPI, Feign, gRPC), routes montées par préfixe côté Express (`app.use('/api', router)`), GraphQL. Les compteurs de la ligne de résumé (URL reconstruites, sans URL lisible, sans route) disent ce qui reste à lire.

## Étape 1 — Chaque chaîne, avec sa fiche d'appel

Lis la chaîne **en entier** : la boucle, puis chaque fonction du chemin, jusqu'à l'I/O. Dis d'abord si elle est **confirmée** ou une **fausse piste** (mauvaise résolution de nom, boucle qui ne contient pas réellement l'appel). Puis établis :

| # | Fait | Pourquoi il conditionne le jugement |
|---|---|---|
| 1 | **Chaîne lue** : chaque étape `fichier:ligne` | sans elle, rien n'est démontré |
| 2 | **Mode d'appel** : séquentiel, parallèle (`Promise.all`, `Task.WhenAll`), déjà par lots, déjà en cache | latence additionnée ou seulement volume d'appels |
| 3 | **Cible** : même table, collection ou endpoint à chaque itération ? Qu'est-ce qui varie (id, payload) ? | on ne regroupe que vers une même cible |
| 4 | **Nature** : lecture ou écriture, effets de bord, idempotence | les écritures demandent plus de prudence |
| 5 | **Dépendances** : l'itération n utilise-t-elle le résultat de n−1 ? L'ordre compte-t-il ? | si oui, pas de regroupement |
| 6 | **Capacité de regroupement** : une variante groupée existe-t-elle déjà (`$in`, `IN (...)`, `findAllById`, `createMany`, `bulkWrite`, endpoint batch, `select_related`, `Include`, DataLoader) ? Cherche-la dans le code. Sinon, où la créer : même service, autre service, API externe hors de contrôle ? | correction locale, structurelle ou impossible |
| 7 | **Erreurs** : échec géré élément par élément (`try/catch` dans la boucle) ? | un lot change le comportement en cas d'échec partiel |
| 8 | **Transactions** et cohérence | regrouper peut changer les frontières de transaction |
| 9 | **Volume et fréquence connus** (configuration, réponses déjà données) | un N borné à 3 ne vaut pas une refonte |

## Étape 2 — Chaque raccord `XFLUX` (portée projet)

Lis l'appel client et le gestionnaire de route. Dis d'abord si le raccord est **confirmé** ou une **fausse piste** (autre route homonyme, préfixe différent, `(route ambiguë)`). Puis établis :
- **multiplicité côté client** : combien d'appels par écran ou par action, en parallèle ou en séquence ;
- **coût par appel côté serveur** : I/O de la route, d'après la fiche de la chaîne serveur ;
- **regroupement possible** : une route qui accepte plusieurs ids (`?ids=`, `POST /search`) existe-t-elle ? Sinon, la créer est **structurel** (nouvel endpoint + appelant front) ;
- **sur-chargement** : champs de la réponse réellement lus par le client, quand c'est visible.

## Étape 3 — Analyse transversale des flux chauds

Ce que les chaînes ne montrent pas, à chercher en lisant les points d'entrée les plus exposés :
- **répétitions dans un même flux** : la même requête refaite par deux fonctions d'un même point d'entrée (deux `findOne` par article sur `POST /preparations`) : un cache le temps de la requête, ou un passage de paramètre, manque ;
- les règles marquées **« detect.py : non »** dans `<analyser>/references/` : requêtes non bornées (COM-11), absence de cache (COM-10), retries sans backoff (COM-12), calcul invariant en boucle (COM-08), jointures inconditionnelles pour des filtres optionnels dans le SQL dynamique (COM-18), énumérations multiples…

## Sortie

À côté de chaque lot, `<lot sans .json>.faits.json` :
```
{"lot": "flux-NNN", "fiches": [{"id": "FLUX-NNN", "chaine": "confirmée" | "fausse piste", "raison",
  "chaine_lue": ["fichier:ligne fonction", ...], "mode_appel", "cible", "nature", "dependances",
  "regroupement", "erreurs", "transactions", "volume_frequence", "repetition_dans_le_flux",
  "questions": [...]}]}
```
Dans `<out>`, `couche3.faits.json` (portée projet) :
```
{"lot": "couche3", "raccords": [{"id": "XFLUX-NNN", "raccord": "confirmé" | "fausse piste", "raison",
  "multiplicite_client", "cout_serveur", "regroupement", "sur_chargement", "questions": [...]}]}
```
Et `transversal.faits.json`, au format des candidats de la couche 1 (`rule` : la règle de la fiche) :
```
{"lot": "transversal", "candidats": [{"file", "line", "rule", "motif": "confirmé",
  "faits": {"frequence", "volume", "contexte", "contraintes", "intention"}, "questions": [...]}]}
```

Réponds en une ligne : N chaînes confirmées, M fausses pistes, R raccords confirmés, T constats transversaux.

**Appelé directement** : une fois les faits établis, invoque `greenskill-analyser` avec `faits=<audit>`. Il juge ce qu'il reçoit.
