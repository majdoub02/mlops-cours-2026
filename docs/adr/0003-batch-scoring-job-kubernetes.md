# ADR-0003 — Scorer l'effectif complet avec un Job Kubernetes plutôt qu'avec l'API

- **Statut :** proposé
- **Date :** 2026-12-17
- **Auteur(s) :** @Roua0000
- **Relu par :** @majdoub02
- **Périmètre :** extension ext/batch-scoring
- **Liens :** PR `ext/batch-scoring`, [batch/](../../batch/), [ADR-0002](0002-explain-api.md) (explications en ligne)

## Contexte

Le service en ligne (KServe, Lab 5) score un salarié à la fois, à la demande. Les RH ont aussi
besoin de scorer **tout l'effectif d'un coup** (revue mensuelle du risque de départ, re-score
complet après un changement de `@champion`). Il faut le faire avec le **même** modèle
(`scoring-model@champion`), le **même** seuil (`decision_threshold` du run, issu de la
matrice de coûts de `dataset.yaml`) et le **même** contrat de données (suite Great
Expectations du Lab 3) que l'API, sans dégrader sa latence. Contraintes : cluster kind sur
un portable, aucune ligne perdue, lignes invalides isolées, résultat rejouable, métriques
visibles dans la stack du Lab 7.

## Options envisagées

| Option | Avantages | Inconvénients |
|---|---|---|
| A. Appeler `/predict` en boucle (ou par lots) | Rien à construire ; même graphe ONNX que la prod | Charge la prod (autoscaling KServe, latence de `/predict` et `/explain`) ; débit limité par le réseau ; ni fichier de rejets ni reprise |
| B. **Job Kubernetes** (image du pipeline + `batch/score_batch.py`) | Isolé de la prod ; lecture par morceaux, donc mémoire bornée ; mêmes versions de bibliothèques que l'entraînement ; planifiable en CronJob | Une image et un manifest de plus ; le modèle est rechargé depuis MLflow à chaque run |
| C. Composant KFP | Traçabilité KFP, enchaînable après le CT | Plus lourd pour un simple fichier ; l'UI KFP n'apporte rien au scoring seul |

## Décision

Nous utilisons **un Job Kubernetes** (option B). Il charge `models:/scoring-model@champion`
et son seuil, lit le CSV sur S3 par morceaux, applique ligne par ligne les règles **lues**
dans `gx/expectations/scoring_contract.json` (bornes, modalités connues, valeurs manquantes),
puis écrit `predictions.csv`, `rejects.csv` et `summary.json` sur S3. Les trois fichiers
sont toujours écrits : si aucune ligne n'est valide, `predictions.csv` ne contient que
l'en-tête. Un fichier de 0 octet arrête le Job (code 2). Ses métriques (durée,
lignes/s, taux de rejet) partent au Pushgateway du Lab 7.

Raison principale : le batch ne doit pas consommer la capacité de l'API en ligne, qui sert
aussi `/explain` (ADR-0002). Avec la lecture par morceaux, la mémoire dépend de la taille du
morceau, pas de celle du fichier. Mesure (`batch/benchmark.py`, un processus neuf par run,
mémoire de pointe `ru_maxrss`, jeu IBM HR complet rééchantillonné, `reports/batch/benchmark.md`) :

| Fichier | Morceau | Mémoire de pointe |
|---|---|---|
| 14 700 lignes (×10) | 1 000 | 145 Mo |
| 147 000 lignes (×100) | 1 000 | 145 Mo |
| 147 000 lignes (×100) | 10 000 | 191 Mo |
| 147 000 lignes (×100) | tout le fichier | 494 Mo |

Avec le morceau par défaut (10 000), le Job reste sous sa limite de 768 Mi. Ces chiffres
viennent d'un poste Linux, pas du pod : dans le cluster, `kubectl top pod -n scoring-batch`
pendant le run donne l'ordre de grandeur réel (l'image ajoute le runtime MLflow).

## Conséquences

- **Positives :** prod non perturbée ; chaque ligne d'entrée est scorée ou rejetée avec sa
  raison (contrôle `rows_in = rows_scored + rows_rejected`) ; rejeu identique avec un
  horodatage figé ; rien d'écrit en dur (colonnes, cible, classe positive et bornes viennent
  de `dataset.yaml` et de `gx/`).
- **Négatives / dette acceptée :** le batch utilise le pipeline scikit-learn (MLflow) et l'API
  le graphe ONNX ; le test de cohérence surveille l'écart. On rouvrira la décision si l'écart
  de probabilité dépasse 1e-4 ou si un run dépasse 10 minutes (Job parallèle par partitions).
- **Vérification :** `uv run pytest tests/test_batch_scoring.py` (CI) et `bash batch/e2e.sh`
  (démo sur le cluster : dépôt S3, Job, rejeu, cohérence avec KServe, Pushgateway, débit ×100).
