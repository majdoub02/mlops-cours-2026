# Extension `ext/batch-scoring` — Scoring batch ★★ (C3)

Scorer un fichier entier de salariés en une fois, à côté du service en ligne, avec le même
modèle `scoring-model@champion`, le même seuil et le même contrat de données.

| Fichier | Rôle |
|---|---|
| `score_batch.py` | Le job : lecture S3 par morceaux, validation ligne à ligne (règles de `gx/`), scoring, écriture de `predictions.csv`, `rejects.csv`, `summary.json`, métriques Pushgateway |
| `Dockerfile` | Image `scoring-batch` construite sur l'image du pipeline (mêmes versions que l'entraînement) |
| `job.yaml` | Namespace `scoring-batch` + Job Kubernetes (paramètres dans la ConfigMap `scoring-batch-run`) |
| `consistency.py` | Critère de réussite : batch == API KServe sur un échantillon |
| `benchmark.py` | Débit et mémoire de pointe sur un fichier 100 fois plus gros (rééchantillonné), un processus par run |
| `e2e.sh` | Démo complète et rejouable sur le cluster |
| `../tests/test_batch_scoring.py` | Tests (CI) : lignes in = out, rejets isolés, lot entièrement rejeté, fichier vide, colonne manquante, rejeu, cohérence avec l'API |
| `../docs/adr/0003-batch-scoring-job-kubernetes.md` | La décision : Job Kubernetes plutôt qu'API ligne à ligne ou KFP |

## Lancer

```bash
set -a && source .env && set +a && make pf
uv run pytest -q tests/test_batch_scoring.py   # sans cluster
bash batch/e2e.sh                               # démo sur le cluster
```

En local, sans cluster :

```bash
uv run python -m batch.score_batch --input data/processed/test.csv \
  --output reports/batch/local --model-onnx packaging/model/model.onnx
```

## Sorties

`predictions.csv` : `row_id` (numéro de ligne du fichier d'entrée), `probability`,
`prediction` (1 = classe positive de `dataset.yaml`), `decision`, `model_version`,
`scored_at`, puis les colonnes d'origine. `rejects.csv` : `row_id`, `reject_reason` (règles
violées), colonnes d'origine. `summary.json` : comptes, durée, lignes/s, taux de rejet,
mémoire de pointe (`peak_rss_mb`).

Cas limites, à connaître côté consommateur :

| Entrée | Sortie |
|---|---|
| Toutes les lignes invalides | `predictions.csv` avec l'en-tête seul, `rejects.csv` complet, `summary.json` |
| Fichier réduit à l'en-tête | les trois fichiers, `predictions.csv` et `rejects.csv` avec l'en-tête seul |
| Fichier de 0 octet | pas de sortie, code retour 2, log `batch_scoring_failed` |
| Colonne attendue absente | le job échoue (`Colonnes absentes`) : le contrat n'est pas respecté |

## MLflow : quelle variable pour télécharger le modèle ?

Le serveur MLflow propose des téléchargements directs vers S3 avec l'adresse interne
`http://s3.storage:8333`, joignable seulement depuis le cluster.

- **Dans le pod** (`job.yaml`) : cette adresse est joignable, aucune variable n'est nécessaire.
- **Sur le poste** (`e2e.sh`, `consistency.py`, `benchmark.py` avec `@champion`) : il faut
  `MLFLOW_ENABLE_MULTIPART_DOWNLOAD=false` pour que le téléchargement passe par le serveur
  MLflow. `MLFLOW_ENABLE_PROXY_MULTIPART_DOWNLOAD` vaut déjà `false` par défaut : la mettre
  à `false` ne change rien.

Si le téléchargement des artefacts échoue ailleurs, poser
`MLFLOW_ENABLE_MULTIPART_DOWNLOAD=false` est la première chose à essayer.

Métriques Prometheus (Pushgateway, job `scoring-batch`) : `batch_scoring_rows{status}`,
`batch_scoring_duration_seconds`, `batch_scoring_rows_per_second`,
`batch_scoring_reject_ratio`, `batch_scoring_last_success_timestamp_seconds`.
