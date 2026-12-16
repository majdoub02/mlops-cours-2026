"""Tests de l'extension explain-api : additivité, parité avec SHAP, robustesse, latence."""

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT))
sys.path.append(str(ROOT / "packaging"))
from app.explain import Explainer, sentence  # noqa: E402

from src.explain_params import build_explain_params  # noqa: E402

NUMERIC = ["age", "income", "years"]
CATEGORICAL = ["travel", "dept"]


def make_pipeline():
    """Même structure que DatasetConfig.build_preprocessor() + LogisticRegression."""
    rng = np.random.default_rng(42)
    n = 400
    X = pd.DataFrame(
        {
            "age": rng.integers(18, 60, n).astype(float),
            "income": rng.normal(5000, 1500, n),
            "years": rng.integers(0, 20, n).astype(float),
            "travel": rng.choice(["rare", "frequent", "never"], n),
            "dept": rng.choice(["sales", "rnd", "hr"], n),
        }
    )
    X.loc[rng.choice(n, 20, replace=False), "income"] = np.nan
    X.loc[rng.choice(n, 20, replace=False), "dept"] = np.nan
    z = 0.05 * (40 - X["age"]) + (X["travel"] == "frequent") * 1.2 + (X["dept"] == "sales") * 0.6
    y = (z + rng.normal(0, 0.8, n) > 0.9).astype(int)
    pre = ColumnTransformer(
        [
            (
                "num",
                Pipeline(
                    [("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]
                ),
                NUMERIC,
            ),
            (
                "cat",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="most_frequent")),
                        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
                    ]
                ),
                CATEGORICAL,
            ),
        ]
    )
    pipe = Pipeline(
        [
            ("preprocess", pre),
            ("model", LogisticRegression(C=0.1, class_weight="balanced", max_iter=1000)),
        ]
    )
    pipe.fit(X, y)
    return pipe, X


@pytest.fixture(scope="module")
def setup():
    pipe, X = make_pipeline()
    params = build_explain_params(pipe, NUMERIC, CATEGORICAL, X)
    params = json.loads(json.dumps(params))  # aller-retour JSON, comme explain.json
    return pipe, X, Explainer(params)


def rows_of(X):
    return [
        {k: (None if pd.isna(v) else (v if isinstance(v, str) else float(v))) for k, v in r.items()}
        for r in X.to_dict("records")
    ]


def test_additivite_exacte(setup):
    """base + somme des contributions = log-odds du pipeline scikit-learn."""
    pipe, X, ex = setup
    rows = rows_of(X.head(100))
    phi, logit = ex.contributions(rows)
    assert np.allclose(ex.base_value + phi.sum(axis=1), logit, atol=1e-9)
    assert np.allclose(logit, pipe.decision_function(X.head(100)), atol=1e-9)
    assert np.allclose(1 / (1 + np.exp(-logit)), pipe.predict_proba(X.head(100))[:, 1], atol=1e-9)


def test_parite_avec_shap_linear_explainer(setup):
    """Mêmes valeurs que shap.LinearExplainer (Lab 8), regroupées par variable d'origine."""
    shap = pytest.importorskip("shap")
    pipe, X, ex = setup
    pre, clf = pipe.named_steps["preprocess"], pipe.named_steps["model"]
    background = pre.transform(X)
    # max_samples = tout le fond : sinon SHAP sous-échantillonne à 100 lignes (moyenne approchée)
    masker = shap.maskers.Independent(background, max_samples=len(background))
    explainer = shap.LinearExplainer(clf, masker)
    sv = explainer.shap_values(pre.transform(X.head(50)))
    phi, _ = ex.contributions(rows_of(X.head(50)))
    assert np.allclose(sv @ ex._agg, phi, atol=1e-9)
    assert abs(float(np.ravel(explainer.expected_value)[0]) - ex.base_value) < 1e-9


def test_valeurs_manquantes_comme_le_pipeline(setup):
    pipe, X, ex = setup
    X2 = X.head(40).copy()
    X2.loc[X2.index[:10], "age"] = np.nan
    X2.loc[X2.index[10:20], "travel"] = np.nan
    _, logit = ex.contributions(rows_of(X2))
    assert np.allclose(logit, pipe.decision_function(X2), atol=1e-9)
    # None et chaîne vide : même traitement qu'une valeur absente
    row = rows_of(X.head(1))[0]
    a = ex.contributions([row | {"travel": None}])[1]
    b = ex.contributions([row | {"travel": ""}])[1]
    assert np.allclose(a, b)


def test_categorie_inconnue_ignoree(setup):
    pipe, X, ex = setup
    X2 = X.head(5).copy()
    X2["dept"] = "inconnu"
    _, logit = ex.contributions(rows_of(X2))
    assert np.allclose(logit, pipe.decision_function(X2), atol=1e-9)


def test_stabilite_et_ordre(setup):
    _, X, ex = setup
    rows = rows_of(X.head(5))
    a, b = ex.explain(rows, k=3), ex.explain(rows, k=3)
    assert a == b
    for e in a:
        mags = [abs(c["contribution"]) for c in e["contributions"]]
        assert mags == sorted(mags, reverse=True)
        assert len(e["contributions"]) == 3
        assert e["text"].startswith("Principaux facteurs de la décision :")


def test_k_borne_au_nombre_de_variables(setup):
    _, X, ex = setup
    e = ex.explain(rows_of(X.head(1)), k=999)[0]
    assert len(e["contributions"]) == len(NUMERIC) + len(CATEGORICAL)


def test_deux_demandes_proches_decisions_opposees(setup):
    """Une seule variable change (travel) : l'écart de log-odds est celui de la contribution."""
    _, X, ex = setup
    base = rows_of(X.head(1))[0]
    low, high = base | {"travel": "never"}, base | {"travel": "frequent"}
    e_low, e_high = ex.explain([low, high], k=5)
    delta = e_high["logit"] - e_low["logit"]
    c = {x["feature"]: x["contribution"] for x in ex.explain([high], k=5)[0]["contributions"]}
    c0 = {x["feature"]: x["contribution"] for x in ex.explain([low], k=5)[0]["contributions"]}
    assert delta == pytest.approx(c["travel"] - c0["travel"], abs=1e-9)


def test_phrase_lisible():
    s = sentence(
        [
            {"feature": "OverTime", "value": "Yes", "contribution": 0.96, "effect": "increase"},
            {"feature": "Age", "value": 41.0, "contribution": -0.2, "effect": "decrease"},
        ],
        "Yes",
    )
    assert "OverTime = Yes" in s and "augmente" in s
    assert "Age = 41" in s and "réduit" in s


def test_schema_inconnu_refuse(setup):
    with pytest.raises(ValueError):
        Explainer({"schema": 99})


def test_latence_budget(setup):
    """Budget : 50 demandes expliquées en moins de 50 ms (calcul numpy, sans SHAP)."""
    _, X, ex = setup
    rows = rows_of(X.head(50))
    ex.explain(rows)
    t0 = time.perf_counter()
    for _ in range(20):
        ex.explain(rows)
    assert (time.perf_counter() - t0) / 20 < 0.05
