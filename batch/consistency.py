# Fichier : batch/consistency.py
"""Critère de réussite : sur un échantillon, prédictions batch == prédictions de l'API.

    python -m batch.consistency --predictions reports/batch/demo/predictions.csv \\
        --input data/processed/test.csv --url http://localhost:30080 --host <hôte KServe>

Envoie N lignes scorées par le batch (@champion, scikit-learn via MLflow) à l'API en ligne
(@champion exporté en ONNX, servi par KServe) et compare probabilités et décisions.
Écrit reports/batch/consistency.json ; code de sortie 1 si une décision diffère.
"""

import argparse
import json
import sys
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from src.dataset_config import load_config


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--predictions", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--url", default="http://localhost:30080")
    ap.add_argument("--host", default="", help="en-tête Host (passerelle Kourier)")
    ap.add_argument("-n", type=int, default=50)
    ap.add_argument("--tolerance", type=float, default=1e-4)
    args = ap.parse_args()

    cfg = load_config()
    preds = pd.read_csv(args.predictions).head(args.n)
    rows = pd.read_csv(args.input).iloc[preds["row_id"]]
    rows = rows[cfg.numeric + cfg.categorical]
    rows[cfg.numeric] = rows[cfg.numeric].astype("float64")
    body = json.dumps({"instances": json.loads(rows.to_json(orient="records"))}).encode()
    headers = {"Content-Type": "application/json"}
    if args.host:
        headers["Host"] = args.host
    req = urllib.request.Request(f"{args.url}/predict", data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        api = json.load(r)

    api_proba = np.array([p["probability"] for p in api["predictions"]])
    api_pred = np.array([p["prediction"] for p in api["predictions"]])
    gap = float(np.max(np.abs(api_proba - preds["probability"].to_numpy())))
    same = int((api_pred == preds["prediction"].to_numpy()).sum())
    report = {
        "rows": len(preds),
        "same_decision": same,
        "max_probability_gap": gap,
        "batch_model_version": str(preds["model_version"].iloc[0]),
        "api_model_version": api["model_version"],
        "ok": same == len(preds) and gap <= args.tolerance,
    }
    Path("reports/batch").mkdir(parents=True, exist_ok=True)
    Path("reports/batch/consistency.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
