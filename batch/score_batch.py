# Fichier : batch/score_batch.py
"""Extension ext/batch-scoring : scorer un fichier entier de salariés en une fois.

Le service en ligne (KServe, Lab 5) score un salarié à la fois, en quelques
millisecondes. Le scoring batch traite un fichier complet (par exemple tout l'effectif, chaque
mois, pour la revue RH du risque de départ) à côté de ce service, avec le MÊME modèle
(@champion), le MÊME seuil de décision et le MÊME contrat de données (dataset.yaml + suite
Great Expectations du Lab 3).

    python -m batch.score_batch --input s3://batch/input/salaries.csv \\
                                --output s3://batch/output/run-001

Sorties (dans le dossier --output, local ou S3) :
  predictions.csv  une ligne par salarié valide : row_id, probabilité, décision, modèle,
                   horodatage, puis les colonnes d'origine
  rejects.csv      une ligne par salarié invalide, avec la ou les règles violées
  summary.json     comptes, durée, débit, mémoire de pointe, version du modèle
Les trois fichiers sont TOUJOURS écrits, même si aucune ligne n'est valide (lot entièrement
rejeté, ou fichier réduit à l'en-tête) : predictions.csv ne contient alors que l'en-tête.
Un fichier sans en-tête (0 octet) arrête le job avec le code 2 : pas de colonnes, pas de
contrat vérifiable.
Les métriques du job (durée, lignes/s, rejets) partent au Pushgateway si PUSHGATEWAY_URL
est défini, et sont toujours écrites en JSON structuré sur la sortie standard.

Lecture par morceaux (--chunksize) : la mémoire reste bornée quelle que soit la taille du
fichier. Rejouer le job sur le même fichier avec le même modèle donne la même sortie
(l'horodatage vient de --scored-at ou, à défaut, de l'heure de lancement du job).
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import time
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.dataset_config import DatasetConfig, load_config  # noqa: E402

SUITE_PATH = ROOT / "gx" / "expectations" / "scoring_contract.json"
OUTPUT_COLUMNS = ["row_id", "probability", "prediction", "decision", "model_version", "scored_at"]

ProbaFn = Callable[[pd.DataFrame], np.ndarray]  # DataFrame des features -> P(classe positive)


# ------------------------------------------------------------------ validation par ligne
@dataclass
class RowRules:
    """Les règles du contrat du Lab 3, appliquées ligne par ligne.

    Elles sont LUES dans la suite Great Expectations versionnée (gx/), pas réécrites ici :
    si le contrat change (python -m src.validate_data --build-suite), le batch suit.
    """

    required: list[str]
    not_null: set[str] = field(default_factory=set)
    numeric: set[str] = field(default_factory=set)
    bounds: dict[str, tuple[float | None, float | None]] = field(default_factory=dict)
    allowed: dict[str, set[str]] = field(default_factory=dict)

    @classmethod
    def from_suite(cls, cfg: DatasetConfig, suite_path: Path = SUITE_PATH) -> RowRules:
        rules = cls(required=list(cfg.features), numeric=set(cfg.numeric))
        if not suite_path.exists():  # pas de suite : contrôle de structure et de type seulement
            return rules
        for exp in json.loads(suite_path.read_text())["expectations"]:
            kw, kind = exp["kwargs"], exp["type"]
            col = kw.get("column")
            if col == cfg.target or (col and col not in cfg.features):
                continue  # la cible n'est pas connue au moment du scoring
            if kind == "expect_column_values_to_not_be_null" and "mostly" not in kw:
                rules.not_null.add(col)
            elif kind == "expect_column_values_to_be_between":
                rules.bounds[col] = (kw.get("min_value"), kw.get("max_value"))
            elif kind == "expect_column_values_to_be_in_set":
                rules.allowed[col] = {str(v) for v in kw["value_set"]}
        return rules

    def check(self, chunk: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
        """Renvoie (features typées, raisons) ; raison vide = ligne valide."""
        missing = [c for c in self.required if c not in chunk.columns]
        if missing:  # erreur de structure : tout le fichier est inexploitable
            raise ValueError(f"Colonnes absentes du fichier : {missing}")
        X = chunk[self.required].copy()
        reasons = pd.Series("", index=chunk.index, dtype=object)

        def flag(mask: pd.Series, message: str) -> None:
            reasons[mask] = reasons[mask] + np.where(reasons[mask] == "", "", "; ") + message

        for col in self.required:
            raw = X[col]
            if col in self.numeric:
                values = pd.to_numeric(raw, errors="coerce")
                flag(raw.notna() & values.isna(), f"{col}: valeur non numérique")
                lo, hi = self.bounds.get(col, (None, None))
                if lo is not None:
                    flag(values < lo, f"{col}: < {lo:g}")
                if hi is not None:
                    flag(values > hi, f"{col}: > {hi:g}")
                X[col] = values.astype("float64")
            else:
                text = raw.where(raw.isna(), raw.astype(str).str.strip())
                if col in self.allowed:
                    flag(text.notna() & ~text.isin(self.allowed[col]), f"{col}: modalité inconnue")
                X[col] = text
            if col in self.not_null:
                flag(raw.isna(), f"{col}: valeur manquante")
        return X, reasons


# ------------------------------------------------------------------------ modèles
def mlflow_champion(
    name: str = "scoring-model", alias: str = "champion"
) -> tuple[ProbaFn, str, float]:
    """Charge models:/<name>@<alias> (pipeline scikit-learn) et son seuil de décision."""
    import mlflow
    from mlflow import MlflowClient

    client = MlflowClient()
    mv = client.get_model_version_by_alias(name, alias)
    model = mlflow.sklearn.load_model(f"models:/{name}/{mv.version}")
    logged = client.get_run(mv.run_id).data.params.get("decision_threshold")
    threshold = float(logged) if logged is not None else load_config().cost_threshold()
    return (lambda X: model.predict_proba(X)[:, 1]), str(mv.version), threshold


def onnx_model(path: str | Path) -> tuple[ProbaFn, str, float]:
    """Le modèle ONNX figé du Lab 4 (même graphe que l'API) : sans MLflow, pour les tests."""
    import onnxruntime as ort

    cfg = load_config()
    path = Path(path)
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    meta_path = path.with_name("metadata.json")
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}

    def proba(X: pd.DataFrame) -> np.ndarray:
        feed = {c: X[[c]].to_numpy(dtype=np.float64) for c in cfg.numeric}
        feed |= {c: X[[c]].fillna("").to_numpy(dtype=object) for c in cfg.categorical}
        (p,) = session.run(["probabilities"], feed)
        return p[:, 1]

    threshold = float(meta.get("threshold", cfg.cost_threshold()))
    return proba, str(meta.get("model_version", "unknown")), threshold


# ------------------------------------------------------------------ entrées / sorties
def _is_s3(uri: str) -> bool:
    return str(uri).startswith("s3://")


def _s3():
    import boto3

    return boto3.client("s3", endpoint_url=os.getenv("AWS_ENDPOINT_URL"))


def _split(uri: str) -> tuple[str, str]:
    bucket, _, key = uri[len("s3://") :].partition("/")
    return bucket, key


def read_chunks(uri: str, chunksize: int) -> Iterator[pd.DataFrame]:
    """Lit le CSV par morceaux, en flux (S3 ou disque) : mémoire bornée."""
    if _is_s3(uri):
        bucket, key = _split(uri)
        source = _s3().get_object(Bucket=bucket, Key=key)["Body"]
    else:
        source = uri
    # Tout en texte : la validation fait elle-même les conversions (et détecte les erreurs)
    try:
        reader = pd.read_csv(source, chunksize=chunksize, dtype=str, keep_default_na=True)
    except pd.errors.EmptyDataError as exc:
        raise EmptyInputError(f"{uri} : fichier vide (pas même un en-tête)") from exc
    yield from reader


class EmptyInputError(ValueError):
    """Fichier d'entrée de 0 octet : aucune colonne, donc aucun contrat à vérifier."""


def peak_rss_mb() -> float:
    """Mémoire résidente de pointe du processus (Linux : ru_maxrss est en Ko)."""
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


class Sink:
    """Écrit un CSV morceau par morceau (en-tête une seule fois), localement puis vers S3."""

    def __init__(self, path: Path):
        self.path, self.started = path, False
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)

    def write(self, df: pd.DataFrame, columns: list[str]) -> None:
        if not self.started:
            pd.DataFrame(columns=columns).to_csv(self.path, index=False)
            self.started = True
        if len(df):
            df.to_csv(self.path, mode="a", header=False, index=False)


def publish(local_dir: Path, output: str) -> None:
    if not _is_s3(output):
        return
    bucket, prefix = _split(output.rstrip("/"))
    client = _s3()
    for f in sorted(local_dir.iterdir()):
        client.upload_file(str(f), bucket, f"{prefix}/{f.name}")


def push_metrics(summary: dict[str, Any], job: str = "scoring-batch") -> bool:
    """Pousse les métriques du run au Pushgateway (format texte Prometheus, sans dépendance)."""
    url = os.getenv("PUSHGATEWAY_URL")
    if not url:
        return False
    url = url if url.startswith("http") else f"http://{url}"
    lines = [
        "# TYPE batch_scoring_rows gauge",
        f'batch_scoring_rows{{status="scored"}} {summary["rows_scored"]}',
        f'batch_scoring_rows{{status="rejected"}} {summary["rows_rejected"]}',
        "# TYPE batch_scoring_duration_seconds gauge",
        f"batch_scoring_duration_seconds {summary['duration_seconds']}",
        "# TYPE batch_scoring_rows_per_second gauge",
        f"batch_scoring_rows_per_second {summary['rows_per_second']}",
        "# TYPE batch_scoring_reject_ratio gauge",
        f"batch_scoring_reject_ratio {summary['reject_ratio']}",
        "# TYPE batch_scoring_last_success_timestamp_seconds gauge",
        f"batch_scoring_last_success_timestamp_seconds {time.time():.0f}",
        "",
    ]
    model = summary["model_version"]
    req = urllib.request.Request(
        f"{url}/metrics/job/{job}/model_version/{model}",
        data="\n".join(lines).encode(),
        method="PUT",
        headers={"Content-Type": "text/plain; version=0.0.4"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10):
            return True
    except OSError as exc:  # Pushgateway absent ou injoignable : le job ne doit pas échouer
        print(json.dumps({"event": "pushgateway_unreachable", "url": url, "error": str(exc)}))
        return False


# ------------------------------------------------------------------------ le job
def run(
    input_uri: str,
    output: str,
    proba_fn: ProbaFn,
    model_version: str,
    threshold: float,
    chunksize: int = 10_000,
    scored_at: str | None = None,
    cfg: DatasetConfig | None = None,
    rules: RowRules | None = None,
    workdir: Path | None = None,
) -> dict[str, Any]:
    cfg = cfg or load_config()
    rules = rules or RowRules.from_suite(cfg)
    scored_at = scored_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    local = Path(output) if not _is_s3(output) else (workdir or Path("reports/batch/_s3_staging"))
    preds = Sink(local / "predictions.csv")
    rejects = Sink(local / "rejects.csv")
    positive = str(cfg.positive_class)

    start = time.perf_counter()
    n_in = n_ok = n_ko = 0
    for chunk in read_chunks(input_uri, chunksize):
        chunk.index = pd.RangeIndex(n_in, n_in + len(chunk))  # row_id = numéro de ligne du fichier
        n_in += len(chunk)
        X, reasons = rules.check(chunk)
        ok = reasons == ""
        out = pd.DataFrame(columns=OUTPUT_COLUMNS)
        if ok.any():
            p = np.asarray(proba_fn(X[ok]), dtype=float)
            out = pd.DataFrame(
                {
                    "row_id": chunk.index[ok],
                    "probability": np.round(p, 6),
                    "prediction": (p >= threshold).astype(int),
                    "model_version": model_version,
                    "scored_at": scored_at,
                }
            )
            out.insert(3, "decision", np.where(out["prediction"] == 1, positive, "other"))
            out = pd.concat([out.reset_index(drop=True), chunk[ok].reset_index(drop=True)], axis=1)
        preds.write(out, OUTPUT_COLUMNS + list(chunk.columns))  # en-tête même si tout est rejeté
        bad = chunk[~ok].copy()
        bad.insert(0, "reject_reason", reasons[~ok])
        bad.insert(0, "row_id", bad.index)
        rejects.write(bad, ["row_id", "reject_reason", *chunk.columns])
        n_ok += int(ok.sum())
        n_ko += int((~ok).sum())
    duration = time.perf_counter() - start

    summary = {
        "input": input_uri,
        "output": output,
        "model_version": model_version,
        "threshold": threshold,
        "scored_at": scored_at,
        "chunksize": chunksize,
        "rows_in": n_in,
        "rows_scored": n_ok,
        "rows_rejected": n_ko,
        "reject_ratio": round(n_ko / n_in, 6) if n_in else 0.0,
        "duration_seconds": round(duration, 3),
        "rows_per_second": round(n_in / duration, 1) if duration else 0.0,
        "peak_rss_mb": peak_rss_mb(),
    }
    assert n_ok + n_ko == n_in, "chaque ligne d'entrée doit être scorée OU rejetée"
    (local / "summary.json").write_text(json.dumps(summary, indent=2))
    publish(local, output)
    summary["pushed_to_pushgateway"] = push_metrics(summary)
    print(json.dumps({"event": "batch_scoring_done", **summary}))  # log structuré (Loki)
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--input", required=True, help="CSV d'entrée (chemin local ou s3://…)")
    ap.add_argument("--output", required=True, help="dossier de sortie (local ou s3://…)")
    ap.add_argument("--chunksize", type=int, default=int(os.getenv("CHUNKSIZE", "10000")))
    ap.add_argument("--model-onnx", help="modèle ONNX local au lieu de MLflow @champion")
    ap.add_argument("--model-name", default=os.getenv("MODEL_NAME", "scoring-model"))
    ap.add_argument("--model-alias", default=os.getenv("MODEL_ALIAS", "champion"))
    ap.add_argument("--scored-at", default=os.getenv("SCORED_AT"), help="horodatage figé (rejeu)")
    args = ap.parse_args(argv)

    if args.model_onnx:
        proba_fn, version, threshold = onnx_model(args.model_onnx)
    else:
        proba_fn, version, threshold = mlflow_champion(args.model_name, args.model_alias)
    try:
        run(args.input, args.output, proba_fn, version, threshold, args.chunksize, args.scored_at)
    except EmptyInputError as exc:
        print(json.dumps({"event": "batch_scoring_failed", "error": str(exc)}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
