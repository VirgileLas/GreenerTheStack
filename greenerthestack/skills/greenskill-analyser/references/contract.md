# Contrat des spécialistes — juge ↔ spécialistes

Tout skill spécialiste (dans ce plugin : `green-ci` et `green-test-node`) respecte ce contrat, comme les checks d'hygiène produits par `scan.py` et ceux que `score.py` tire des verdicts sur le code. C'est ce qui permet au juge (`greenskill-analyser`) de consolider les constats, de les noter et de comparer les dépôts dans le temps.

## 1. Invocation

Le juge appelle le spécialiste avec ces arguments :

```
repo=<chemin absolu du dépôt>
out=<audit>/depots/<id>/findings/<nom-du-skill>.json
profile=<audit>/depots/<id>/profile.json        (portée projet)
```

Le spécialiste :
1. lit `profile.json` (stack, frameworks, `project_types`), s'il est fourni, et, dans `references/profiles.md` du juge, les sections des `project_types` du dépôt : il doit couvrir les pièges de ces sections qui relèvent de sa techno ;
2. évalue **toutes** ses règles applicables, y compris celles qui sont conformes (les notes 2 entrent dans le calcul) ;
3. écrit le fichier `out` au format §3, puis répond en 3 lignes au maximum (nombre de règles, de constats 0/1, et le pire constat).

**Mode autonome**, sans argument `out` : il audite le dossier courant et rend directement un rapport Markdown avec la même grille.

## 2. Règles de conduite

- **Lecture seule** sur le dépôt audité. On n'écrit que le fichier `out`.
- **Pas de preuve, pas de note.** Une preuve est `fichier:ligne`, une commande avec son résultat, ou une absence constatée après une recherche nommée. Sans preuve, la note est `"NV"`.
- **Recherches sobres** : ne fouiller que les fichiers suivis (`git grep -n`, `git ls-files | grep`), jamais `node_modules`, `dist` ou `vendor`. Un audit de sobriété qui balaie 200 000 fichiers vendored se contredit.
- Aucune commande qui déclenche de l'infra, du réseau ou une écriture (`docker build`, `npm install`, `terraform plan`…) sans accord explicite de l'utilisateur. **Exception** : les lectures d'API en lecture seule via une CLI déjà authentifiée (`gh run list`, `gh run view`) sont autorisées pour mesurer.

## 3. Fichier de constats

```json
{
  "repo": "api-orders",
  "skill": "green-ci",
  "version": "0.1.0",
  "checks": [
    {
      "rule": "CI-02",
      "domain": "ci",
      "title": "Cache des dépendances",
      "note": 0,
      "evidence": [".github/workflows/ci.yml:24"],
      "finding": "npm ci sans cache à chaque job (3 jobs)",
      "fix": "actions/setup-node avec `cache: npm`",
      "priority": "P1",
      "effort": "S",
      "waste": { "value": 600, "unit": "min CI/mois", "basis": "≈3 min × 200 runs (gh run list, 30 j)" }
    },
    { "rule": "CI-04", "domain": "ci", "title": "Durée maximale des jobs", "note": 2,
      "evidence": [".github/workflows/ci.yml:8"] }
  ]
}
```

| Champ | Obligatoire | Valeurs |
|---|---|---|
| `rule` | oui | `PREFIXE-NN`, stable d'une version à l'autre (suivi dans le temps) |
| `domain` | oui | voir §4 |
| `title` | oui | intitulé court de la règle |
| `note` | oui | `2` conforme · `1` partiel · `0` absent ou violé · `"NA"` sans objet · `"NV"` non vérifiable |
| `evidence` | oui, liste non vide | sinon `score.py` convertit la note en `NV` |
| `finding`, `fix`, `priority`, `effort` | si la note vaut 0 ou 1 | constat, action concrète (extrait avant/après si utile), priorité, effort |
| `waste` | si estimable | `value` et `unit` seulement si la valeur est mesurée ou calculée ; sinon `basis` seul, qualitatif. **Ne jamais inventer un chiffre.** |

## 4. Domaines

| Domaine | Couvre |
|---|---|
| `repo` | hygiène du dépôt : artefacts versionnés, gros fichiers, lockfiles, taille de l'historique (checks `REPO-*` produits par `scan.py`) |
| `ci` | pipelines : cache, déclencheurs, concurrence, matrices, timeouts, crons, artefacts |
| `container` | images et compose : multi-stage, `.dockerignore`, cache de couches, image de base, taille |
| `deps` | dépendances : inutilisées, en double, lourdes, runtime vs dev, poids du paquet publié |
| `runtime` | code exécuté : requêtes, I/O, retries, polling, cache, logs, pagination |
| `tests` | suite de tests : durée, attentes fixes (`sleep`), infra relancée, réseau réel, parallélisme |
| `frontend` | bundle, images, polices, scripts tiers, cache HTTP des assets |
| `data` | jobs planifiés, chargements complets, formats, rétention |
| `infra` | IaC : dimensionnement, environnements toujours allumés, rétention des logs et du stockage |

Un spécialiste peut noter plusieurs domaines.

**Producteurs dans ce plugin** : `repo` (`scan.py`), `runtime` (verdicts du juge sur le code, via `score.py`), `ci` (`green-ci`), `tests` (`green-test-node`, Node.js seulement). Les domaines `container`, `deps`, `frontend`, `data` et `infra` n'ont **pas encore de spécialiste** : `scan.py` détecte quand un dépôt en relèverait (`green-docker`, `green-frontend`, `green-terraform` dans `specialists`) pour que le rapport les liste en « non couvert » et écrive « score partiel », jamais pour les noter. Le score affiche les domaines notés.

## 5. Priorité et effort

- **P1** : gaspillage **récurrent à chaque exécution** (chaque push, requête ou build), ou risque d'emballement (retry sans plafond, boucle, cron toutes les minutes).
- **P2** : gaspillage récurrent mais borné, ou ponctuel et important (gros clone, image de 2 Go).
- **P3** : hygiène ou confort, gain faible.
- **Effort** : **S** < 1 h · **M** < 1 jour · **L** > 1 jour.

## 6. Calcul (implémenté par `scripts/score.py`, jamais à la main)

- Score d'un domaine = Σ notes / (2 × nombre de checks notés 0/1/2) × 100.
- Score d'un dépôt = moyenne des domaines notés, pondérée par les poids des `project_types` (`scan.py`, `weights_for`). Un domaine sans check noté sort du calcul.
- Gain d'un constat = (2 − note) / (2 × n_domaine) × poids_domaine / Σ poids × 100 : ce sont les points récupérés si le check passe à 2.
- Classement : priorité, puis gain ÷ coût de l'effort (S=1, M=3, L=8).
- Multi-dépôts : score global = moyenne des dépôts. Une règle en échec dans au moins 2 dépôts est un **pattern systémique**, à corriger une seule fois (workflow réutilisable, image de base commune…).

## 7. Écrire un nouveau spécialiste

Son `SKILL.md` contient :
- un préfixe de règles unique (`CI`, `DOCK`, `NODE`…) ;
- par règle : id, domaine, critères 2/1/0, commande de recherche sobre, piège classique et correction type ;
- un renvoi vers ce contrat pour le format de sortie.

Ajouter ensuite la détection correspondante dans `route()` de `scan.py`.
