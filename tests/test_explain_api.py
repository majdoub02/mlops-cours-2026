"""Tests de la route POST /explain (extension explain-api), avec le mini-modèle de conftest.py.

Le fixture `explain_api` sert le mini-modèle ET un explain.json construit depuis un pipeline
sklearn entraîné sur les mêmes données synthétiques (mêmes coefficients, à float32 près).
"""

import contextlib
import importlib
import json
import math
import shutil
import sys

import pytest
from fastapi.testclient import TestClient
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from pipelines.gitops import payload
from src.explain_params import build_explain_params


@contextlib.contextmanager
def _serve_client(folder):
    """Importe app.serve sur `folder` (comme le fixture `api` de conftest.py) et rend un client."""
    patch = pytest.MonkeyPatch()
    patch.setenv("MODEL_PATH", str(folder / "model.onnx"))
    patch.setenv("APP_VERSION", "9.9.9")
    patch.delenv("DECISION_THRESHOLD", raising=False)
    sys.modules.pop("app.serve", None)
    try:
        serve = importlib.import_module("app.serve")
        with TestClient(serve.app) as client:
            yield client
    finally:
        patch.undo()
        sys.modules.pop("app.serve", None)


def _folder_with_explain(mini_model, contract, make_frame, base, model_version):
    cfg = contract
    X, y = cfg.split_xy(make_frame(cfg))
    pipe = Pipeline(
        [
            (
                "preprocess",
                ColumnTransformer(
                    [
                        (
                            "num",
                            Pipeline(
                                [
                                    ("impute", SimpleImputer(strategy="median")),
                                    ("scale", StandardScaler()),
                                ]
                            ),
                            cfg.numeric,
                        ),
                        (
                            "cat",
                            Pipeline(
                                [
                                    ("impute", SimpleImputer(strategy="most_frequent")),
                                    (
                                        "onehot",
                                        OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                                    ),
                                ]
                            ),
                            cfg.categorical,
                        ),
                    ]
                ),
            ),
            ("model", LogisticRegression()),
        ]
    ).fit(X, y)
    params = build_explain_params(pipe, cfg.numeric, cfg.categorical, X)
    params |= {"model_version": model_version, "run_id": "test", "onnx_sha256": "test"}
    base.mkdir(parents=True, exist_ok=True)
    shutil.copy(mini_model, base / "model.onnx")
    shutil.copy(mini_model.with_name("metadata.json"), base / "metadata.json")
    (base / "explain.json").write_text(json.dumps(params))
    return base


@pytest.fixture(scope="module")
def explain_api(mini_model, contract, make_frame, tmp_path_factory):
    folder = _folder_with_explain(
        mini_model, contract, make_frame, tmp_path_factory.mktemp("model_explain"), "test"
    )
    with _serve_client(folder) as client:
        yield client


def _rows(contract, make_frame, n=5):
    """n lignes variées (valeurs réalistes, pas le 1.0 constant de payload())."""
    X, _ = contract.split_xy(make_frame(contract, n=n, seed=7))
    return json.loads(X.to_json(orient="records"))


def test_explain_indisponible_sans_fichier(api):
    """Le fixture `api` sert le mini-modèle SANS explain.json : 503, pas 500."""
    r = api.post("/explain", json=payload())
    assert r.status_code == 503


def test_explain_indisponible_si_autre_version(mini_model, contract, make_frame, tmp_path):
    folder = _folder_with_explain(mini_model, contract, make_frame, tmp_path / "m", "autre")
    with _serve_client(folder) as client:
        assert client.post("/explain", json=payload()).status_code == 503
        assert client.post("/predict", json=payload()).status_code == 200  # /predict intact


def test_additivite_et_coherence_avec_predict(explain_api, contract, make_frame):
    rows = _rows(contract, make_frame)
    k = len(contract.features)  # toutes les variables : la somme est alors complète
    body = explain_api.post(f"/explain?k={k}", json={"instances": rows}).json()
    pred = explain_api.post("/predict", json={"instances": rows}).json()["predictions"]
    assert body["model_version"] == "test"
    assert len(body["explanations"]) == len(rows)
    for e, p in zip(body["explanations"], pred, strict=True):
        total = e["base_value"] + sum(c["contribution"] for c in e["contributions"])
        assert total == pytest.approx(e["logit"], abs=1e-6)  # SHAP exact : somme = logit
        assert 1 / (1 + math.exp(-e["logit"])) == pytest.approx(e["probability"], abs=1e-4)
        assert e["probability"] == pytest.approx(p["probability"], abs=1e-9)  # même ONNX
        assert e["prediction"] == p["prediction"] == int(p["probability"] >= body["threshold"])


def test_top_k_trie_par_importance(explain_api, contract, make_frame):
    rows = _rows(contract, make_frame, n=2)
    for k in (1, 3):
        body = explain_api.post(f"/explain?k={k}", json={"instances": rows}).json()
        for e in body["explanations"]:
            sizes = [abs(c["contribution"]) for c in e["contributions"]]
            assert len(sizes) == k
            assert sizes == sorted(sizes, reverse=True)
            for c in e["contributions"]:
                assert c["effect"] == ("increase" if c["contribution"] > 0 else "decrease")
            assert body["positive_class"] in e["text"]


def test_k_par_defaut_et_variables_d_origine(explain_api, contract):
    e = explain_api.post("/explain", json=payload()).json()["explanations"][0]
    assert len(e["contributions"]) == min(5, len(contract.features))
    for c in e["contributions"]:
        assert c["feature"] in contract.features  # jamais une colonne one-hot


def test_categorie_inconnue_et_valeur_manquante(explain_api, contract):
    row = payload()["instances"][0] | {contract.features[0]: None}  # payload : « inconnu »
    r = explain_api.post("/explain?k=3", json={"instances": [row]})
    assert r.status_code == 200
    for c in r.json()["explanations"][0]["contributions"]:
        assert math.isfinite(c["contribution"])


def test_requetes_invalides(explain_api, contract):
    ok = payload()["instances"][0]
    n_max = 50  # MAX_EXPLAIN_BATCH par défaut
    bad = {
        "vide": ({"instances": []}, ""),
        "trop_de_lignes": ({"instances": [ok] * (n_max + 1)}, ""),
        "colonne_en_trop": ({"instances": [ok | {"inconnue": 1}]}, ""),
        "colonne_manquante": (
            {"instances": [{k: v for k, v in ok.items() if k != contract.features[0]}]},
            "",
        ),
        "k_nul": ({"instances": [ok]}, "?k=0"),
        "k_trop_grand": ({"instances": [ok]}, f"?k={len(contract.features) + 1}"),
    }
    for nom, (body, query) in bad.items():
        r = explain_api.post(f"/explain{query}", json=body)
        assert r.status_code == 422, nom


def test_metriques_explain(explain_api):
    explain_api.post("/explain", json=payload(n=2))
    text = explain_api.get("/metrics").text
    assert "ml_explanations_total" in text
    assert "ml_explain_latency_seconds_count" in text
