---
name: greenskill-connecteur
description: >-
  Inventaire des fins de flux en base d'un dossier ou d'un projet, livré en JSON pour un autre skill : quelles
  tables, collections ou modèles le code atteint, en lecture ou en écriture, depuis quels points d'entrée, en
  boucle ou non, dans quel service et vers quelle base, avec ce que chaque entité représente pour le métier et
  l'agrégat possible. N'analyse pas et n'optimise pas la base. Utiliser quand greenskill-analyser l'appelle, ou
  quand l'utilisateur demande un inventaire des accès à la base, des entités métier, des agrégats possibles, ou
  quelle base chaque microservice utilise.
---

# greenskill-connecteur — fins de flux en base, pour un autre skill

Un livrable, pas une analyse de la base : ni schéma, ni index, ni plan d'exécution. `<skill>` désigne le dossier de ce skill ; le script est dans `<analyser>` = `<skill>/../greenskill-analyser`. Ne modifie aucun fichier de code.

## Entrées

- **Appelé par greenskill-analyser** : `connecteur=<out>/db-connecteur.json`, déjà produit par le script.
- **Appelé directement** : produis-le, dans un dossier hors du code analysé (le script refuse sinon) :
  ```bash
  python3 <analyser>/scripts/detect.py <cible> --connecteur <out>/db-connecteur.json
  ```

## Ce que le script a rempli (format `greenskill.db-connecteur/1`)

- `services` : un par paquet (manifeste), avec ses `bases` (type, hôte, nom), lues dans la configuration (`.env*`, `application*.yml`, `appsettings*.json`, `schema.prisma`, `settings.py`), dans l'`environment` des services `docker-compose` qui ont un `build`, ou à défaut dans les dépendances. **Jamais d'identifiants** : d'une URL de connexion, seuls le type, l'hôte et le nom sont gardés ; une base passée par variable d'environnement ne donne que le nom de la variable. `acces_non_attribues` : accès dont l'entité n'a pas été reconnue ;
- `entites` : par service, chaque table, collection ou modèle atteint, avec ses `acces` (`fichier:ligne`, fonction, lecture ou écriture, en boucle, chaînes `FLUX`, points d'entrée), les `noms_vus` (`Order`, `orders`), `base` et `aussi_dans` (même entité dans d'autres services) ;
- `co_acces` : par point d'entrée, les entités lues et écrites ensemble ;
- `bases_partagees` : une même base utilisée par plusieurs services ; `bases_docker_compose` : les conteneurs de base déclarés.

## Ce que tu complètes, dans le fichier

Pour chaque entité, **sans analyser la base** :
- `metier` : ce que l'entité représente pour le métier, en une phrase, d'après son nom, ses routes et les champs lus dans le code. Termine par « (à confirmer) » si c'est déduit du seul nom ;
- `agregat` : la racine d'agrégat proposée (elle-même si c'est une racine) ; `agregat_raison` : les indices, par ordre de force : entités **écrites ensemble** par un même point d'entrée (même frontière de cohérence), accès toujours via la racine, même service. Signale le couplage : entité présente dans plusieurs services (`aussi_dans`), base partagée entre services. `null` si rien ne permet de trancher.

Pour les `acces_non_attribues` nombreux, regarde quelques lignes : si un motif revient (client maison, nom de collection en variable), signale-le dans ta réponse.

Vérifie ensuite que le fichier est un JSON valide : `python3 -m json.tool <fichier> > /dev/null`.

## Sortie

Réponds en 3 lignes au plus : chemin du fichier, nombre d'entités et de services, bases partagées ou couplages notables.
