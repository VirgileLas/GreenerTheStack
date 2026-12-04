---
name: greenskill-stack
description: >-
  Sous-skill de greenskill-analyser, couche 1 : établit les FAITS sur les mauvais usages propres à une stack
  (C#, Java, Python, JavaScript/TypeScript, Go : concaténation en boucle, recherches O(n²), regex ou clients HTTP
  recréés, I/O synchrones ou non bufferisées, copies répétées, N+1 visibles ligne à ligne…), sans rendre de
  verdict : le jugement est fait par greenskill-analyser. Utiliser quand greenskill-analyser l'appelle, ou quand
  l'utilisateur demande seulement de vérifier les usages de la stack d'un extrait, d'un fichier ou d'un dossier,
  sans les flux. Pour une analyse green complète, utiliser greenskill-analyser.
---

# greenskill-stack — couche 1 : faits sur les usages de la stack

Tu établis des **faits**, jamais de verdict. `<skill>` désigne le dossier de ce skill ; les ressources partagées sont dans `<analyser>` = `<skill>/../greenskill-analyser` (fiches `references/`, script `scripts/detect.py`). Ne modifie aucun fichier de code.

## Entrées

- **Appelé par greenskill-analyser** : `lot=<audit>/code/lot-NNN.json` (un ou plusieurs), ou `extrait` : le code est dans la conversation.
- **Appelé directement** sur un fichier ou un dossier : crée un dossier de travail `<audit>` hors du code analysé (`mktemp -d`), puis lance la carte :
  ```bash
  python3 <analyser>/scripts/detect.py <cible> --batch <audit>/code
  ```
  Traite chacun des `lot-NNN.json` de `<audit>/code`.

## Étape 1 — Fiches de règles

Lis `<analyser>/references/commun.md` et la fiche de chaque langage de la cible. Dans un lot, ne lis que les sections de ses `rules`.

| Extensions | Fiche |
|---|---|
| `.cs` | `csharp.md` |
| `.java` | `java.md` |
| `.py` | `python.md` |
| `.js .mjs .cjs .jsx .ts .tsx` | `javascript.md` |
| `.go` | `go.md` |
| `.sql`, mappers `.xml` (COM-17, COM-19) | `commun.md` seule |

Pour un autre langage (PHP, Kotlin, Ruby, Rust…), applique `commun.md` et les équivalents évidents des fiches, et signale qu'il n'y a pas de fiche dédiée.

Sur un **extrait**, il n'y a pas de script : parcours toi-même les règles des fiches, y compris celles marquées « detect.py : non ».

## Étape 2 — Faits, par candidat

Lis `context` (ouvre `file` autour de `line` s'il ne suffit pas), puis applique les critères **« Confirmer »** de la section `ref`.
- **Motif** : confirmé, ou faux positif (avec la raison en une phrase).
- **Faits** :
  - **fréquence** : points d'entrée du candidat (`flows`), ou « ponctuel », ou « inconnue » si rien ne la donne ;
  - **volume** : taille des collections et par quoi elle est bornée, si on peut la voir ;
  - **contexte** : production, script, migration, initialisation ;
  - **contraintes** visibles ;
  - **intention** : commentaire, nommage, test qui vérifie l'ordre.
- **Faits manquants**, formulés comme des questions à l'utilisateur.

## Sortie

Pour chaque lot, écris `<lot sans .json>.faits.json` à côté de lui :
```
{"lot": "lot-NNN", "candidats": [{"file", "line", "rule",
  "motif": "confirmé" | "faux positif", "raison" (si faux positif),
  "faits": {"frequence", "volume", "contexte", "contraintes", "intention"},
  "questions": ["fait manquant, formulé comme une question"]}]}
```
Sur un extrait, rends la même structure dans ta réponse (`file` : « extrait », `line` : ligne dans l'extrait).

Réponds en une ligne : N confirmés, M faux positifs.

**Appelé directement** : une fois les faits établis, invoque `greenskill-analyser` avec `faits=<audit>` (ou, pour un extrait, en lui laissant les faits de la conversation). Il juge ce qu'il reçoit : ici la couche 1 seule.
