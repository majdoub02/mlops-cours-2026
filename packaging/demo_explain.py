"""Démo de l'extension explain-api : deux requêtes presque identiques, deux décisions opposées.

Cherche dans data/processed/train.csv un employé juste sous le seuil, puis la plus petite
modification d'UNE variable (valeur observée dans le jeu d'entraînement) qui le fait passer
au-dessus. Écrit les deux corps de requête et affiche les deux explications.

    python packaging/demo_explain.py            # écrit /tmp/demo_a.json et /tmp/demo_b.json
"""

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def candidates(df: pd.DataFrame, numeric: list[str], categorical: list[str]) -> dict[str, list]:
    """Valeurs de remplacement plausibles : modalités observées, déciles pour les numériques."""
    out = {c: sorted(df[c].dropna().unique().tolist()) for c in categorical}
    for c in numeric:
        out[c] = sorted(df[c].dropna().quantile([i / 10 for i in range(11)]).unique().tolist())
    return out


def find_pair(explainer, df, numeric, categorical, threshold, positive_class, k=5):
    """(ligne A, ligne B, variable, ancienne valeur, nouvelle valeur) : A sous le seuil,
    B au-dessus, B = A avec UNE valeur changée. On préfère un changement visible dans
    l'explication (variable parmi les k premières de B), puis le plus petit écart."""
    feats = numeric + categorical
    rows = json.loads(df[feats].to_json(orient="records"))
    probas = [r["probability"] for r in explainer.explain(rows, k=1, positive_class=positive_class)]
    eligible = sorted(
        (i for i, p in enumerate(probas) if 0.5 * threshold <= p < threshold),
        key=lambda i: threshold - probas[i],
    )
    # les plus proches du seuil, puis un échantillon régulier du reste
    bases = eligible[:150] + eligible[150 :: max(1, (len(eligible) - 150) // 250)][:250]
    pool = candidates(df, numeric, categorical)
    best = None  # (non visible, écart, A, B, variable, ancienne, nouvelle)
    for i in bases:
        for feat in feats:
            variants = [{**rows[i], feat: v} for v in pool[feat] if v != rows[i][feat]]
            if not variants:
                continue
            res = explainer.explain(variants, k=k, positive_class=positive_class)
            for variant, r in zip(variants, res, strict=True):
                if r["probability"] < threshold:
                    continue
                visible = feat in {c["feature"] for c in r["contributions"]}
                key = (not visible, r["probability"] - probas[i])
                if best is None or key < best[0]:
                    best = (key, rows[i], variant, feat, rows[i][feat], variant[feat])
    return None if best is None else best[1:]


def main() -> int:
    sys.path[:0] = [str(ROOT), str(ROOT / "packaging" / "app")]
    from explain import Explainer

    from src.dataset_config import load_config

    cfg = load_config(ROOT / "dataset.yaml")
    meta = json.loads((ROOT / "packaging/model/metadata.json").read_text())
    explainer = Explainer.from_file(ROOT / "packaging/model/explain.json")
    df = pd.read_csv(ROOT / "data/processed/train.csv")
    pair = find_pair(
        explainer,
        df,
        cfg.numeric,
        cfg.categorical,
        float(meta["threshold"]),
        str(cfg.positive_class),
    )
    if pair is None:
        print("Aucune paire trouvée : essayez max_base plus grand.")
        return 1
    a, b, feat, old, new = pair
    Path("/tmp/demo_a.json").write_text(json.dumps({"instances": [a]}))
    Path("/tmp/demo_b.json").write_text(json.dumps({"instances": [b]}))
    print(
        f"Seuil de décision : {meta['threshold']}  |  variable modifiée : {feat} : {old} -> {new}"
    )
    for nom, row in (("A", a), ("B", b)):
        r = explainer.explain([row], k=5, positive_class=str(cfg.positive_class))[0]
        decision = (
            "ALERTE (départ probable)" if r["probability"] >= meta["threshold"] else "pas d'alerte"
        )
        print(f"\n[{nom}] probabilité {r['probability']:.4f} -> {decision}\n    {r['text']}")
    print(
        "\nÀ rejouer sur l'API :\n  curl -s -X POST 'localhost:8000/explain?k=5' "
        "-H 'Content-Type: application/json' -d @/tmp/demo_a.json | python3 -m json.tool"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
