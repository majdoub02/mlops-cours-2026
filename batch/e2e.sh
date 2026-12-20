#!/usr/bin/env bash
# Fichier : batch/e2e.sh — démo rejouable de l'extension ext/batch-scoring
# Prérequis : socle des Labs 0-8 sur le cluster kind, `make pf` actif, .env chargé.
#   bash batch/e2e.sh
# Étapes : dépôt d'un fichier sur S3 -> Job Kubernetes -> résultats lus -> rejeu identique ->
#          cohérence avec l'API KServe -> métriques au Pushgateway -> débit ×100 -> tests.
set -euo pipefail
cd "$(dirname "$0")/.."
step() { printf '\n=== %s ===\n' "$*"; }
[ -f .env ] && { set -a; source .env; set +a; }
# Téléchargement du modèle depuis le poste : passer par le serveur MLflow (voir batch/README.md)
export MLFLOW_ENABLE_MULTIPART_DOWNLOAD=false

REG=localhost:5001
VERSION=1.0.0
NS=scoring-batch
OUT=reports/batch
SCORED_AT=2026-12-12T00:00:00+00:00   # figé : le rejeu doit donner un fichier identique
PIPELINE_IMAGE=$(uv run python -c "from pipelines.components import PIPELINE_IMAGE as i; print(i)")
mkdir -p "$OUT/demo" "$OUT/replay"

step "0. Tests unitaires de l'extension (pas de cluster)"
uv run pytest -q tests/test_batch_scoring.py

step "1. Fichier de salariés déposé sur S3 (test.csv sans la cible + 3 lignes invalides)"
uv run python - <<'PY'
import boto3, os, pandas as pd
from src.dataset_config import load_config
cfg = load_config()
df = pd.read_csv("data/processed/test.csv").drop(columns=[cfg.target])
bad = df.head(3).copy()
bad.loc[bad.index[0], cfg.numeric[0]] = "abc"            # pas un nombre
bad.loc[bad.index[1], cfg.numeric[0]] = -999999          # hors bornes du contrat
bad.loc[bad.index[2], cfg.categorical[0]] = "INCONNU"    # modalité jamais vue
pd.concat([df, bad]).to_csv("reports/batch/salaries.csv", index=False)
s3 = boto3.client("s3", endpoint_url=os.environ["AWS_ENDPOINT_URL"])
if "batch" not in [b["Name"] for b in s3.list_buckets()["Buckets"]]:
    s3.create_bucket(Bucket="batch")
s3.upload_file("reports/batch/salaries.csv", "batch", "input/salaries.csv")
print(f"s3://batch/input/salaries.csv : {len(df) + 3} lignes ({len(df)} valides + 3 invalides)")
PY

step "2. Image du Job (base : ${PIPELINE_IMAGE})"
docker build -f batch/Dockerfile -t "${REG}/scoring-batch:${VERSION}" \
  --build-arg PIPELINE_IMAGE="${PIPELINE_IMAGE}" --build-arg VERSION="${VERSION}" .
docker push "${REG}/scoring-batch:${VERSION}"
kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" create secret generic s3-credentials \
  --from-literal=AWS_ACCESS_KEY_ID="$AWS_ACCESS_KEY_ID" \
  --from-literal=AWS_SECRET_ACCESS_KEY="$AWS_SECRET_ACCESS_KEY" \
  --dry-run=client -o yaml | kubectl apply -f -

run_job() {  # $1 = préfixe de sortie S3 ; la ConfigMap porte les paramètres du run
  kubectl -n "$NS" delete job scoring-batch --ignore-not-found --wait=true
  kubectl -n "$NS" create configmap scoring-batch-run \
    --from-literal=INPUT_URI=s3://batch/input/salaries.csv \
    --from-literal=OUTPUT_URI="s3://batch/output/$1" \
    --from-literal=CHUNKSIZE=200 \
    --from-literal=SCORED_AT="${SCORED_AT}" \
    --dry-run=client -o yaml | kubectl apply -f -
  kubectl apply -f batch/job.yaml
  if ! kubectl -n "$NS" wait --for=condition=complete job/scoring-batch --timeout=600s; then
    kubectl -n "$NS" describe job scoring-batch | tail -15
    kubectl -n "$NS" get pods -o wide
    kubectl -n "$NS" logs job/scoring-batch --tail=30 || true
    return 1
  fi
  kubectl -n "$NS" logs job/scoring-batch | tail -1
}
fetch() {  # $1 = préfixe S3, $2 = dossier local
  uv run python - "$1" "$2" <<'PY'
import boto3, os, sys
s3 = boto3.client("s3", endpoint_url=os.environ["AWS_ENDPOINT_URL"])
for name in ("predictions.csv", "rejects.csv", "summary.json"):
    s3.download_file("batch", f"output/{sys.argv[1]}/{name}", f"{sys.argv[2]}/{name}")
PY
}

step "3. Job Kubernetes : scoring de s3://batch/input/salaries.csv"
run_job demo
fetch demo "$OUT/demo"
cat "$OUT/demo/summary.json"
echo "--- 3 premières prédictions"; head -4 "$OUT/demo/predictions.csv" | cut -c1-120
echo "--- rejets"; cut -c1-120 "$OUT/demo/rejects.csv"
uv run python - <<'PY'
import json, pandas as pd
s = json.load(open("reports/batch/demo/summary.json"))
n_in = len(pd.read_csv("reports/batch/salaries.csv"))
assert s["rows_in"] == n_in == s["rows_scored"] + s["rows_rejected"], s
assert s["rows_rejected"] == 3, s
print(f"OK : {n_in} lignes en entrée = {s['rows_scored']} scorées + {s['rows_rejected']} rejetées")
PY

step "4. Rejeu : même fichier, même modèle -> même sortie"
run_job replay
fetch replay "$OUT/replay"
if cmp -s "$OUT/demo/predictions.csv" "$OUT/replay/predictions.csv"; then
  echo "OK : predictions.csv identique au premier run ($(sha256sum "$OUT/demo/predictions.csv" | cut -c1-16))"
else
  echo "ÉCHEC : le rejeu diffère"; exit 1
fi

step "5. Cohérence batch / API en ligne (KServe) sur 50 salariés"
HOST=$(kubectl get isvc scoring-model -n scoring -o jsonpath='{.status.url}' | sed -E 's#^[a-z]+://##; s#/.*$##')
uv run python -m batch.consistency --predictions "$OUT/demo/predictions.csv" \
  --input reports/batch/salaries.csv --url http://localhost:30080 --host "$HOST" \
  || echo "ATTENTION : écart batch/API (versions du modèle différentes ? voir consistency.json)"

step "6. Métriques du job dans le Pushgateway (Lab 7)"
kubectl -n monitoring port-forward svc/prometheus-pushgateway 9091:9091 >/dev/null 2>&1 &
PF=$!; sleep 3
curl -s localhost:9091/metrics | grep '^batch_scoring' | tee "$OUT/pushgateway.txt" || echo "(Pushgateway absent : métriques en log JSON)"
kill "$PF" 2>/dev/null || true

step "7. Débit sur un fichier 100 fois plus gros"
uv run python -m batch.benchmark --factor 100

step "Terminé : résultats dans $OUT/"
ls "$OUT"
