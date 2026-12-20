# Fichier : tests/test_batch_scoring.py
"""Tests de l'extension ext/batch-scoring (sans MLflow ni cluster : tournent en CI).

Le modèle est le mini-modèle ONNX des fixtures (même contrat que le modèle du Lab 4) ; le
contrat de données est la suite Great Expectations versionnée dans gx/.
"""

import json

import numpy as np
import pandas as pd
import pytest

from batch.score_batch import OUTPUT_COLUMNS, RowRules, main, onnx_model, run
from src.dataset_config import load_config


@pytest.fixture
def requests_csv(contract, tmp_path):
    """Des salariés valides au sens du contrat gx/ : modalités et bornes observées."""
    rules = RowRules.from_suite(contract)
    rng = np.random.default_rng(1)
    n = 237  # pas un multiple du chunksize : le dernier morceau est incomplet
    data = {}
    for c in contract.numeric:
        lo, hi = rules.bounds.get(c, (0.0, 100.0))
        lo, hi = lo or 0.0, hi if hi is not None else 100.0
        data[c] = np.round(rng.uniform(lo, lo + (hi - lo) / 2, n), 2)  # au cœur du domaine
    for c in contract.categorical:
        values = sorted(rules.allowed.get(c, {"a", "b"}))
        data[c] = rng.choice(values, n)
    path = tmp_path / "salaries.csv"
    pd.DataFrame(data).to_csv(path, index=False)
    return path


def _model(mini_model):
    return onnx_model(mini_model)


def test_regles_lues_dans_la_suite_gx(contract):
    rules = RowRules.from_suite(contract)
    assert set(rules.required) == set(contract.numeric) | set(contract.categorical)
    assert set(rules.allowed) <= set(contract.categorical)  # pas la cible
    assert contract.target not in rules.allowed


def test_autant_de_lignes_en_sortie_qu_en_entree(requests_csv, mini_model, tmp_path):
    proba, version, threshold = _model(mini_model)
    out = tmp_path / "out"
    summary = run(str(requests_csv), str(out), proba, version, threshold, chunksize=50)
    preds = pd.read_csv(out / "predictions.csv")
    rejects = pd.read_csv(out / "rejects.csv")
    assert summary["rows_in"] == 237 == len(preds) + len(rejects)
    assert list(preds.columns[: len(OUTPUT_COLUMNS)]) == OUTPUT_COLUMNS
    assert preds["row_id"].is_unique and preds["model_version"].eq(version).all()
    assert json.loads((out / "summary.json").read_text())["rows_scored"] == len(preds)


def test_lignes_invalides_isolees(requests_csv, mini_model, contract, tmp_path):
    df = pd.read_csv(requests_csv, dtype=str)
    num, cat = contract.numeric[0], contract.categorical[0]
    df.loc[3, num] = "abc"  # pas un nombre
    df.loc[7, num] = "-5000"  # hors bornes
    df.loc[11, cat] = "modalite-inconnue"  # hors du domaine appris
    bad = tmp_path / "bad.csv"
    df.to_csv(bad, index=False)
    proba, version, threshold = _model(mini_model)
    run(str(bad), str(tmp_path / "out"), proba, version, threshold, chunksize=40)
    rejects = pd.read_csv(tmp_path / "out" / "rejects.csv")
    assert sorted(rejects["row_id"]) == [3, 7, 11]
    assert rejects["reject_reason"].str.len().gt(0).all()
    preds = pd.read_csv(tmp_path / "out" / "predictions.csv")
    assert len(preds) == len(df) - 3 and not preds["row_id"].isin([3, 7, 11]).any()


@pytest.mark.parametrize("cas", ["tout_rejete", "entete_seul"])
def test_predictions_toujours_ecrit(requests_csv, mini_model, contract, tmp_path, cas):
    """Lot entièrement rejeté ou fichier réduit à l'en-tête : les 3 fichiers existent,
    predictions.csv ne contient que l'en-tête (le consommateur n'a pas de cas particulier)."""
    df = pd.read_csv(requests_csv, dtype=str).head(20)
    if cas == "tout_rejete":
        df[contract.numeric[0]] = "abc"
    else:
        df = df.head(0)
    path = tmp_path / f"{cas}.csv"
    df.to_csv(path, index=False)
    proba, version, threshold = _model(mini_model)
    out = tmp_path / "out"
    summary = run(str(path), str(out), proba, version, threshold, chunksize=8)
    preds = pd.read_csv(out / "predictions.csv")
    assert preds.empty and list(preds.columns[: len(OUTPUT_COLUMNS)]) == OUTPUT_COLUMNS
    assert len(pd.read_csv(out / "rejects.csv")) == summary["rows_rejected"] == len(df)
    assert summary["rows_scored"] == 0 and (out / "summary.json").exists()


def test_fichier_vide_code_retour_2(mini_model, tmp_path, capsys):
    vide = tmp_path / "vide.csv"
    vide.write_bytes(b"")
    code = main(
        ["--input", str(vide), "--output", str(tmp_path / "out"), "--model-onnx", str(mini_model)]
    )
    assert code == 2 and "fichier vide" in capsys.readouterr().out


def test_memoire_de_pointe_dans_le_resume(requests_csv, mini_model, tmp_path):
    proba, version, threshold = _model(mini_model)
    summary = run(str(requests_csv), str(tmp_path / "out"), proba, version, threshold)
    assert summary["peak_rss_mb"] > 0


def test_colonne_manquante_fait_echouer_le_job(requests_csv, mini_model, contract, tmp_path):
    df = pd.read_csv(requests_csv).drop(columns=[contract.numeric[0]])
    path = tmp_path / "sans_colonne.csv"
    df.to_csv(path, index=False)
    proba, version, threshold = _model(mini_model)
    with pytest.raises(ValueError, match="Colonnes absentes"):
        run(str(path), str(tmp_path / "out"), proba, version, threshold)


def test_rejouer_donne_la_meme_sortie(requests_csv, mini_model, tmp_path):
    proba, version, threshold = _model(mini_model)
    outputs = []
    for i, chunk in enumerate((25, 1000)):  # le découpage ne change pas le résultat
        out = tmp_path / f"run{i}"
        run(str(requests_csv), str(out), proba, version, threshold, chunk, "2026-12-12T00:00:00")
        outputs.append((out / "predictions.csv").read_bytes())
    assert outputs[0] == outputs[1]


def test_coherence_avec_l_api(requests_csv, mini_model, api, tmp_path):
    """Sur un échantillon, le batch et l'API /predict rendent les mêmes décisions."""
    proba, version, threshold = _model(mini_model)
    run(str(requests_csv), str(tmp_path / "out"), proba, version, threshold)
    preds = pd.read_csv(tmp_path / "out" / "predictions.csv").head(40)
    sample = pd.read_csv(requests_csv).iloc[preds["row_id"]]
    instances = json.loads(sample.to_json(orient="records"))
    api_numeric = set(RowRules.from_suite(load_config()).numeric)
    for row in instances:  # l'API attend des réels pour les colonnes numériques
        for c in row:
            if isinstance(row[c], int) and c in api_numeric:
                row[c] = float(row[c])
    body = api.post("/predict", json={"instances": instances}).json()
    api_proba = np.array([p["probability"] for p in body["predictions"]])
    api_pred = np.array([p["prediction"] for p in body["predictions"]])
    assert body["threshold"] == pytest.approx(threshold)
    np.testing.assert_allclose(preds["probability"], api_proba, atol=1e-5)
    np.testing.assert_array_equal(preds["prediction"], api_pred)


def test_pushgateway_injoignable_ne_fait_pas_echouer(
    requests_csv, mini_model, tmp_path, monkeypatch
):
    monkeypatch.setenv("PUSHGATEWAY_URL", "http://pushgateway.invalid:9091")
    proba, version, threshold = _model(mini_model)
    summary = run(str(requests_csv), str(tmp_path / "out"), proba, version, threshold)
    assert summary["pushed_to_pushgateway"] is False
    assert (tmp_path / "out" / "predictions.csv").exists()
