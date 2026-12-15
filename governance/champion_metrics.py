"""Métriques globales du champion sur le jeu de test (source de la Model Card, section 4)."""

import json
from pathlib import Path

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

from governance.fairness_analysis import load_champion
from src.dataset_config import load_config
from src.train import TEST_CSV

OUT = Path("reports/champion_test_metrics.json")


def main() -> None:
    cfg = load_config()
    model, threshold, version = load_champion()
    X, y = cfg.read_xy(TEST_CSV)
    proba = model.predict_proba(X)[:, 1]
    pred = (proba >= threshold).astype(int)
    tn, fp, fn, tp = (int(v) for v in confusion_matrix(y, pred).ravel())
    report = {
        "model_version": version,
        "decision_threshold": threshold,
        "n_test": len(y),
        "positive_rate": float(np.mean(y)),
        "roc_auc": float(roc_auc_score(y, proba)),
        "average_precision": float(average_precision_score(y, proba)),
        "precision": float(precision_score(y, pred)),
        "recall": float(recall_score(y, pred)),
        "f1": float(f1_score(y, pred)),
        "accuracy": float(accuracy_score(y, pred)),
        "refusal_rate": float(pred.mean()),
        "business_cost": float(cfg.business_cost(y, pred)),
        "cost_flag_everyone": float(cfg.business_cost(y, np.ones(len(y), dtype=int))),
        "cost_flag_nobody": float(cfg.business_cost(y, np.zeros(len(y), dtype=int))),
        "confusion": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
    }
    OUT.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
