# Fichier : batch/benchmark.py
"""Débit ET mémoire du scoring batch sur un fichier 100 fois plus gros (rééchantillonné).

    python -m batch.benchmark [--factor 100] [--model-onnx packaging/model/model.onnx]

Construit reports/batch/bench_input.csv (data/processed/test.csv rééchantillonné avec
remise, sans la cible) et un fichier 10 fois plus petit, puis lance le job une fois par
configuration, chacune dans un processus neuf : la mémoire de pointe (ru_maxrss) de chaque
run est ainsi mesurée séparément. Écrit reports/batch/benchmark.{json,md}.
Par défaut le modèle est @champion (MLflow).

Ce qu'on veut vérifier (ADR-0003) : à taille de morceau égale, la mémoire de pointe ne
dépend pas de la taille du fichier ; elle dépend de la taille du morceau.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

from src.dataset_config import load_config

OUT = Path("reports/batch")
KEYS = ("rows_in", "chunksize", "duration_seconds", "rows_per_second", "peak_rss_mb")


def run_isolated(input_csv: Path, chunk: int, model_onnx: str | None, tag: str) -> dict:
    """Un run du job dans un processus neuf ; renvoie son summary.json."""
    out = OUT / f"bench_out_{tag}"
    cmd = [sys.executable, "-m", "batch.score_batch", "--input", str(input_csv)]
    cmd += ["--output", str(out), "--chunksize", str(chunk)]
    if model_onnx:
        cmd += ["--model-onnx", model_onnx]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    summary = json.loads((out / "summary.json").read_text())
    return {"run": tag, **{k: summary[k] for k in KEYS}}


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
    small_factor = max(args.factor // 10, 1)
    big_csv, small_csv = OUT / "bench_input.csv", OUT / "bench_input_small.csv"
    big.to_csv(big_csv, index=False)
    big.head(len(src) * small_factor).to_csv(small_csv, index=False)

    chunks = [int(c) for c in args.chunks.split(",")]
    results = [run_isolated(big_csv, c, args.model_onnx, f"x{args.factor}_c{c}") for c in chunks]
    # Même morceau, fichier 10 fois plus petit : la mémoire doit rester du même ordre
    results.append(run_isolated(small_csv, 1000, args.model_onnx, f"x{small_factor}_c1000"))
    # Référence : tout le fichier en un seul morceau (ce que la lecture par morceaux évite)
    results.append(run_isolated(big_csv, len(big), args.model_onnx, f"x{args.factor}_entier"))

    report = {"source_rows": len(src), "factor": args.factor, "runs": results}
    (OUT / "benchmark.json").write_text(json.dumps(report, indent=2))
    lines = [
        "# Benchmark du scoring batch : débit et mémoire",
        "",
        f"Source : {len(src)} lignes de test, rééchantillonnées avec remise.",
        "Chaque ligne du tableau est un processus neuf (mémoire de pointe = ru_maxrss).",
        "",
        "| Run | Lignes | Morceau | Durée (s) | Lignes/s | Mémoire de pointe (Mo) |",
        "|---|---|---|---|---|---|",
        *(
            f"| {r['run']} | {r['rows_in']} | {r['chunksize']} | {r['duration_seconds']} "
            f"| {r['rows_per_second']} | {r['peak_rss_mb']} |"
            for r in results
        ),
    ]
    (OUT / "benchmark.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
