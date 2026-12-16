"""Explications SHAP exactes d'un modèle linéaire, en numpy pur (extension explain-api).

Dépendances : numpy seulement (l'image de serving n'embarque ni scikit-learn ni SHAP).
Les paramètres viennent de `explain.json`, écrit à l'export du modèle par
`packaging/app/export_explain.py` (voir src/explain_params.py pour la formule).

Les contributions sont en log-odds et regroupées par VARIABLE D'ORIGINE (les colonnes
one-hot d'une même variable sont additionnées). Additivité exacte :

    base_value + somme(contributions) = log-odds du modèle = logit(probabilité servie)
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

SCHEMA = 1


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.asarray(z, dtype=float)))


def format_value(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


class Explainer:
    def __init__(self, params: dict):
        if params.get("schema") != SCHEMA:
            raise ValueError(f"schéma d'explication inconnu : {params.get('schema')!r}")
        self.model_version = str(params.get("model_version", "unknown"))
        self.intercept = float(params["intercept"])
        self.coef = np.asarray(params["coef"], dtype=float)
        self.background = np.asarray(params["background"], dtype=float)

        num, cat = params["numeric"], params["categorical"]
        self.num_cols: list[str] = list(num["columns"])
        self.median = np.asarray(num["median"], dtype=float)
        self.mean = np.asarray(num["mean"], dtype=float)
        self.scale = np.asarray(num["scale"], dtype=float)
        self.cat_cols: list[str] = list(cat["columns"])
        self.mode: list[str] = list(cat["mode"])
        self._cat_index = [{c: i for i, c in enumerate(cats)} for cats in cat["categories"]]

        n_num = len(self.num_cols)
        self._offsets, pos = [], n_num
        for index in self._cat_index:
            self._offsets.append(pos)
            pos += len(index)
        self.n_columns = pos
        if not len(self.coef) == len(self.background) == self.n_columns:
            raise ValueError("explain.json incohérent : longueurs des vecteurs différentes")

        # Matrice « colonne transformée -> variable d'origine »
        self.features: list[str] = self.num_cols + self.cat_cols
        agg = np.zeros((self.n_columns, len(self.features)))
        for j in range(n_num):
            agg[j, j] = 1.0
        for k, (off, index) in enumerate(zip(self._offsets, self._cat_index, strict=True)):
            agg[off : off + len(index), n_num + k] = 1.0
        self._agg = agg
        self.base_value = float(self.intercept + self.coef @ self.background)

    @classmethod
    def from_file(cls, path: str | Path) -> Explainer:
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def _transform(self, rows: list[dict[str, Any]]) -> np.ndarray:
        """Même prétraitement que le pipeline : médiane / standardisation / mode / one-hot."""
        X = np.zeros((len(rows), self.n_columns))
        for i, row in enumerate(rows):
            for j, col in enumerate(self.num_cols):
                v = row.get(col)
                bad = v is None or (isinstance(v, float) and math.isnan(v))
                x = self.median[j] if bad else float(v)
                X[i, j] = (x - self.mean[j]) / self.scale[j]
            for k, col in enumerate(self.cat_cols):
                v = row.get(col)
                if v is None or v == "":
                    v = self.mode[k]
                pos = self._cat_index[k].get(v)  # catégorie inconnue : colonne à zéro
                if pos is not None:
                    X[i, self._offsets[k] + pos] = 1.0
        return X

    def contributions(self, rows: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
        """(contributions par variable d'origine [n, p], log-odds du modèle [n])."""
        X = self._transform(rows)
        phi = ((X - self.background) * self.coef) @ self._agg
        logit = self.intercept + X @ self.coef
        return phi, logit

    def explain(
        self, rows: list[dict[str, Any]], k: int = 5, positive_class: str = "1"
    ) -> list[dict]:
        phi, logit = self.contributions(rows)
        out = []
        for i, row in enumerate(rows):
            order = np.argsort(-np.abs(phi[i]), kind="stable")[: max(1, min(k, len(self.features)))]
            top = [
                {
                    "feature": self.features[j],
                    "value": row.get(self.features[j]),
                    "contribution": float(phi[i, j]),
                    "effect": "increase" if phi[i, j] > 0 else "decrease",
                }
                for j in order
            ]
            out.append(
                {
                    "logit": float(logit[i]),
                    "probability": float(sigmoid(logit[i])),
                    "base_value": self.base_value,
                    "contributions": top,
                    "text": sentence(top, positive_class),
                }
            )
        return out


def sentence(contributions: list[dict], positive_class: str) -> str:
    """Phrase lisible : « Principaux facteurs de la décision : X = v (augmente …), … »."""
    parts = []
    for c in contributions:
        value = "non renseigné" if c["value"] is None else format_value(c["value"])
        effect = (
            f"augmente la probabilité de « {positive_class} »"
            if c["effect"] == "increase"
            else f"réduit la probabilité de « {positive_class} »"
        )
        parts.append(f"{c['feature']} = {value} ({effect}, {c['contribution']:+.2f})")
    return "Principaux facteurs de la décision : " + " ; ".join(parts) + "."
