"""Extension explain-api : écrit packaging/model/explain.json pour le champion exporté.

Usage (depuis la racine du repo, MLflow joignable, après `set -a && source .env && set +a`) :
    MLFLOW_ENABLE_MULTIPART_DOWNLOAD=false uv run python packaging/app/export_explain.py

Lit scoring-model@champion, vérifie que c'est bien la version déjà exportée en ONNX
(packaging/model/metadata.json) et en tire les paramètres d'explication SHAP exacts
(coefficients, prétraitement, moyennes de fond agrégées). model.onnx n'est PAS modifié.
"""

import json
import os
import sys
from pathlib import Path

import mlflow
import numpy as np
from mlflow import MlflowClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT))
sys.path.append(str(ROOT / "packaging" / "app"))
from explain import Explainer  # noqa: E402

from src.dataset_config import load_config  # noqa: E402
from src.explain_params import build_explain_params  # noqa: E402

MODEL_NAME = os.getenv("MODEL_NAME", "scoring-model")
MODEL_ALIAS = os.getenv("MODEL_ALIAS", "champion")
MODEL_DIR = ROOT / "packaging" / "model"

cfg = load_config(ROOT / "dataset.yaml")
meta = json.loads((MODEL_DIR / "metadata.json").read_text())

mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000"))
mv = MlflowClient().get_model_version_by_alias(MODEL_NAME, MODEL_ALIAS)
if str(mv.version) != str(meta["model_version"]):
    sys.exit(
        f"Le champion est la version {mv.version} mais packaging/model/ contient la version "
        f"{meta['model_version']} : relancer packaging/app/export_onnx.py d'abord."
    )
model = mlflow.sklearn.load_model(f"models:/{MODEL_NAME}/{mv.version}")

X_train, _ = cfg.read_xy(ROOT / "data" / "processed" / "train.csv")
params = build_explain_params(model, cfg.numeric, cfg.categorical, X_train)
params |= {
    "model_version": str(meta["model_version"]),
    "run_id": meta["run_id"],
    "onnx_sha256": meta["onnx_sha256"],
}

# Auto-contrôle : les log-odds recalculés doivent redonner la probabilité du pipeline.
sample = X_train.head(200)
rows = [
    {k: (None if v != v else v) for k, v in r.items()}  # NaN -> None, comme l'API
    for r in sample.to_dict("records")
]
_, logit = Explainer(params).contributions(rows)
proba = 1 / (1 + np.exp(-logit))
gap = float(np.abs(proba - model.predict_proba(sample)[:, 1]).max())
if gap > 1e-9:
    sys.exit(f"Explainer incohérent avec le pipeline (écart max {gap:.2e}) : export annulé.")

(MODEL_DIR / "explain.json").write_text(json.dumps(params, ensure_ascii=False))
size_kb = (MODEL_DIR / "explain.json").stat().st_size / 1024
print(
    f"explain.json écrit ({size_kb:.1f} ko) pour {MODEL_NAME} v{mv.version} · écart max {gap:.1e}"
)
