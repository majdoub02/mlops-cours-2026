"""Paramètres d'explication SHAP exacts d'un pipeline linéaire (extension explain-api).

Pour une régression logistique, la valeur SHAP (indépendance des variables) d'une colonne
transformée j se calcule sans bibliothèque :

    phi_j = coef_j * (x'_j - moyenne_de_fond_j)

où x' est la demande transformée (médiane / standardisation / one-hot) et la moyenne de fond
celle du jeu d'entraînement transformé. L'API de serving (qui n'embarque ni scikit-learn ni
SHAP) relit ces paramètres dans `explain.json` et refait le calcul en numpy.

Ce fichier ne contient que des paramètres du modèle et des moyennes AGRÉGÉES du jeu
d'entraînement : aucune ligne individuelle.
"""

from __future__ import annotations

import numpy as np

SCHEMA = 1


def build_explain_params(
    pipeline, numeric: list[str], categorical: list[str], X_background
) -> dict:
    """Extrait d'un Pipeline ajusté (« preprocess » puis « model ») de quoi expliquer ses décisions.

    `X_background` : DataFrame des features du jeu d'entraînement (colonnes de dataset.yaml).
    """
    pre = pipeline.named_steps["preprocess"]
    clf = pipeline.named_steps["model"]
    if not hasattr(clf, "coef_") or clf.coef_.shape[0] != 1:
        raise ValueError("explain-api ne gère que les classifieurs linéaires binaires")
    if list(clf.classes_) != [0, 1]:
        raise ValueError(f"classes attendues [0, 1] (cible encodée 0/1), reçu {list(clf.classes_)}")

    params: dict = {
        "schema": SCHEMA,
        "model_type": type(clf).__name__,
        "intercept": float(clf.intercept_[0]),
        "coef": [float(c) for c in clf.coef_[0]],
        "numeric": {"columns": list(numeric), "median": [], "mean": [], "scale": []},
        "categorical": {"columns": list(categorical), "mode": [], "categories": []},
    }
    if numeric:
        num = pre.named_transformers_["num"]
        params["numeric"] |= {
            "median": [float(v) for v in num.named_steps["impute"].statistics_],
            "mean": [float(v) for v in num.named_steps["scale"].mean_],
            "scale": [float(v) for v in num.named_steps["scale"].scale_],
        }
    if categorical:
        cat = pre.named_transformers_["cat"]
        params["categorical"] |= {
            "mode": [str(v) for v in cat.named_steps["impute"].statistics_],
            "categories": [
                [str(v) for v in cats] for cats in cat.named_steps["onehot"].categories_
            ],
        }
    background = np.asarray(pre.transform(X_background), dtype=float).mean(axis=0)
    params["background"] = [float(v) for v in background]
    params["n_background"] = int(len(X_background))
    n_columns = len(numeric) + sum(len(c) for c in params["categorical"]["categories"])
    if not len(params["coef"]) == len(params["background"]) == n_columns:
        raise ValueError("incohérence entre le prétraitement et les coefficients du modèle")
    return params
