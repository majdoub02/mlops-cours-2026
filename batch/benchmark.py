# Fichier : batch/benchmark.py
"""Débit du scoring batch sur un fichier 100 fois plus gros (rééchantillonné).

    python -m batch.benchmark [--factor 100] [--model-onnx packaging/model/model.onnx]

Construit reports/batch/bench_input.csv (data/processed/test.csv rééchantillonné avec
remise, sans la cible), le score pour plusieurs tailles de morceaux et écrit
reports/batch/benchmark.{json,md}. Par défaut le modèle est @champion (MLflow).
"""

import argparse
import json
from pathlib import Path

import pandas as pd

from batch.score_batch import mlflow_champion, onnx_model, run
from src.dataset_config import load_config

OUT = Path("reports/batch")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="data/processed/test.csv")
    ap.add_argument("--factor", type=int, default=100)
    ap.add_argument("--chunks", default="1000,10000,50000")
    ap.add_argument("--model-onnx")
    args = ap.parse_args()

    cfg = load_config()
    OUT.mkdir(parents=True, exist_ok=True)
    src = pd.read_csv(args.source).drop(columns=[cfg.target], errors="ignore")
    big = src.sample(n=len(src) * args.factor, replace=True, random_state=42)
    bench_input = OUT / "bench_input.csv"
    big.to_csv(bench_input, index=False)

    if args.model_onnx:
        proba, version, threshold = onnx_model(args.model_onnx)
    else:
        proba, version, threshold = mlflow_champion()
    results = []
    for chunk in (int(c) for c in args.chunks.split(",")):
        s = run(str(bench_input), str(OUT / f"bench_out_{chunk}"), proba, version, threshold, chunk)
        keys = ("chunksize", "rows_in", "duration_seconds", "rows_per_second")
        results.append({k: s[k] for k in keys})
    report = {"source_rows": len(src), "factor": args.factor, "model_version": version}
    report["runs"] = results
    (OUT / "benchmark.json").write_text(json.dumps(report, indent=2))
    lines = [
        f"# Benchmark du scoring batch — modèle v{version}",
        "",
        f"Fichier : {len(big)} lignes ({len(src)} lignes de test × {args.factor}, avec remise).",
        "",
        "| Morceau (lignes) | Lignes | Durée (s) | Lignes/s |",
        "|---|---|---|---|",
        *(
            f"| {r['chunksize']} | {r['rows_in']} | {r['duration_seconds']} "
            f"| {r['rows_per_second']} |"
            for r in results
        ),
    ]
    (OUT / "benchmark.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
