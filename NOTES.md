# Mes notes du cours MLOps

## Reproduire le projet (Lab 1, dataset IBM HR)
- Cloner le repo, puis `uv sync` et `source .venv/bin/activate`.
- Cluster du cours actif (`make up` une seule fois) et port-forwards S3 :8333 et MLflow :5000.
- Identifiants du remote DVC (jamais commités) :
  `dvc remote modify --local storage access_key_id mlops` et
  `dvc remote modify --local storage secret_access_key mlops-lab-secret`.
- Même cluster (remote déjà rempli) : `dvc pull` puis `dvc repro` (tout est « skipping »).
- Autre cluster (remote vide) : `dvc repro` puis `dvc push` ; ne pas commiter le `dvc.lock`
  régénéré (seul le hash du modèle change).
- Dataset : IBM HR Analytics (1470 lignes), hébergé dans le dépôt public ibm-hr-data,
  vérifié par MD5 (src/download.py). Métrique principale : average_precision.
