# Règles communes à tous les outils de CI (CI)

Ces règles décrivent un gaspillage de **pipeline**, quel que soit l'outil. Seule la syntaxe change : elle est dans la fiche de l'outil (`github-actions.md`, `gitlab-ci.md`, `azure-pipelines.md`, `jenkins.md`, `circleci.md`, `bitbucket-pipelines.md`), à la ligne de la même règle. Pour un outil sans fiche (Travis…), applique ces règles avec la documentation de l'outil, et signale qu'il n'y a pas de fiche.

Les numéros reprennent ceux de l'ancien `green-github-actions` (`GHA-NN` → `CI-NN`) : un constat reste comparable d'un audit à l'autre.

Format : **2 / 1 / 0** (critères de note) · **Piège** · **Quantification** (une formule : écris toujours sa base dans `waste.basis`, n'invente jamais de chiffre). Toutes les règles relèvent du domaine `ci`.

**Réglage hors dépôt** : certains comportements se règlent dans l'interface de l'outil, pas dans le fichier (annulation automatique, planifications, rétention). Si la fiche de l'outil l'indique et que rien dans le dépôt ne le montre, la note est `NV`, avec la preuve « réglage hors dépôt : <lequel> », et une question à l'utilisateur.

---

## CI-01 · Annuler les runs obsolètes · P1 · S
- **2** : un nouveau push sur une branche ou une PR annule le run encore en cours pour le même ref, sur tous les pipelines déclenchés par un push ou une PR. **1** : seulement certains pipelines. **0** : jamais.
- **Piège** : annuler un **déploiement** en cours sur la branche principale est dangereux. L'annulation se conditionne (hors branche principale, ou jobs de déploiement non interruptibles).
- **Quantification** : runs obsolètes non annulés × durée médiane d'un run × nombre de jobs.

## CI-02 · Cache des dépendances · P1 · S
- **2** : chaque job qui installe des dépendances a un cache, avec une clé calculée sur le **fichier de verrouillage** (`package-lock.json`, `poetry.lock`, `pom.xml`, `gradle.lockfile`, `packages.lock.json`…). **1** : une partie des jobs, ou une clé sans fichier de verrouillage. **0** : aucun cache.
- **Pièges** : mettre `node_modules` en cache avec `npm ci` ne sert à rien (`npm ci` le supprime) : c'est le cache du gestionnaire (`~/.npm`) qu'il faut garder. Une clé fixe sert un cache périmé ; une clé qui change à chaque run n'est jamais réutilisée.
- **Quantification** : durée de l'étape d'installation × runs par mois × jobs concernés. C'est le temps passé, pas le gain : le préciser.

## CI-03 · Déclencheurs ciblés · P1 · S
- **2** : pas de double déclenchement d'un même commit (pipeline de branche **et** pipeline de PR), filtres de chemins là où c'est utile (docs, monorepo), PR en brouillon ignorées pour les jobs lourds. **1** : un seul de ces défauts. **0** : chaque push lance tout, deux fois quand une PR est ouverte.
- **Piège** : un pipeline sauté par un filtre de chemins peut laisser un **check requis** en attente. Il faut un job de garde, ou un check non requis.
- **Quantification** : runs en double (pushes sur des branches qui ont une PR ouverte) × minutes par run.

## CI-04 · Durée maximale des jobs · P2 · S
- **2** : tous les jobs ont un délai maximal proportionné (2 à 3 fois leur durée normale). **1** : une partie. **0** : aucun, et le défaut de l'outil est long ou infini.
- **Piège** : le défaut varie beaucoup d'un outil à l'autre (fiche de l'outil) : un job bloqué tourne jusqu'à ce défaut.

## CI-05 · Planifications et sondages proportionnés · P1 si 0 · S
- Couvre les crons, le **sondage du dépôt** (polling SCM) et les robots de mise à jour des dépendances (Dependabot, Renovate).
- **2** : aucune planification, ou au plus une par jour avec un besoin évident ; déclenchement par webhook plutôt que par sondage ; robots hebdomadaires ou mensuels avec regroupement des mises à jour. **1** : planification horaire, ou robot quotidien sans regroupement. **0** : planification ou sondage plus fréquent qu'une fois par heure sans justification.
- **Lecture d'un cron** : `*/5 * * * *` = 288 runs par jour ; `0 * * * *` = 24 ; `0 3 * * *` = 1.
- **Piège** : une planification qui tourne **même sans changement** du code refait le même travail. Certains outils savent ne lancer que s'il y a eu des changements (fiche de l'outil).
- **Quantification** : runs par mois × minutes par run. Robots : PR par mois × minutes de CI par PR.

## CI-06 · Matrice proportionnée · P1 si 0 · M
- **2** : au plus 4 combinaisons, ou matrice réduite sur les PR et complète sur la branche principale ou la nuit. **1** : 5 à 12 combinaisons à chaque push. **0** : plus de 12 combinaisons à chaque push.
- **Piège** : désactiver l'arrêt au premier échec (`fail-fast: false` et équivalents) laisse tourner toute la matrice quand un job a déjà échoué. À réserver au diagnostic.
- Croiser avec le profil `library` (matrices de versions).

## CI-07 · Runners adaptés · P1 si 0 · S
- **2** : runners Linux standard partout, sauf besoin de plateforme réel (build iOS ou macOS, tests Windows). **1** : un job Windows ou macOS au besoin discutable, ou une machine plus grosse que nécessaire. **0** : macOS ou grosses machines pour du lint, des tests ou un build web.
- **Ordres de grandeur** : chez la plupart des fournisseurs, une minute macOS est facturée environ 10 minutes Linux et une minute Windows environ 2 (multiplicateurs exacts dans la fiche de l'outil). Un agent auto-hébergé **allumé en permanence** consomme même à vide.
- **Quantification** : minutes du runner × son multiplicateur, en équivalent minutes Linux.

## CI-08 · Ne pas refaire le même travail · P2 · M
- **2** : installation et build faits une fois puis partagés (artefact, cache, espace de travail), et jobs coûteux (e2e, build d'images) placés après les jobs rapides (lint, tests unitaires) par des dépendances entre jobs. **1** : un seul de ces deux points. **0** : le même build refait dans au moins 3 jobs, et l'e2e lancé en parallèle du lint.
- **Piège** : paralléliser n'est pas gaspiller. Mais 5 jobs qui font chacun `install && build` font 5 fois le même travail.

## CI-09 · Récupération du code minimale · P2 · S
- **2** : clone superficiel (profondeur 1, ou faible), sauf pour un outil qui lit l'historique (semantic-release, changelog, `git describe`) ; pas de LFS ni de sous-modules récupérés sans usage. **0** : historique complet dans des jobs qui ne s'en servent pas.
- **Piège** : le défaut varie d'un outil à l'autre (fiche de l'outil) : complet chez certains, superficiel chez d'autres.
- **Quantification** : à croiser avec la taille du dépôt (check `REPO-*`) × runs.

## CI-10 · Artefacts sobres · P3, P2 si volumineux · S
- **2** : durée de conservation explicite et adaptée, artefacts ciblés. **1** : conservation par défaut sur des artefacts petits. **0** : dépendances, dossier de build complet ou images publiés à chaque run avec la conservation par défaut.

## CI-11 · Build d'images avec cache · P1 · S
- `NA` s'il n'y a pas de build d'image en CI.
- **2** : cache de couches réutilisé entre les runs (cache de l'outil de CI, cache dans un registre, BuildKit `--cache-from` et `--cache-to`). **1** : cache partiel (lecture sans écriture). **0** : build sans cache à chaque run.
- Le contenu du Dockerfile relève d'un autre spécialiste (`green-docker`) : ici, seul le cache en CI compte.

## CI-12 · Échecs et relances maîtrisés · P2 · M
- `NV` si l'historique des runs n'est pas disponible.
- **2** : taux d'échec inférieur à 10 % sur les pipelines principaux, relances rares. **1** : 10 à 25 %. **0** : plus de 25 %, ou des relances fréquentes, signe de tests instables.
- **Correction** : identifier les jobs qui échouent, et renvoyer vers le spécialiste des tests (`green-test-node` pour Node.js ; règle `TEST-E4`, réseau réel, et `TEST-E8`, vraies attentes, sont les causes d'instabilité les plus fréquentes).
- **Quantification** : (runs échoués + relances) × minutes par run.
