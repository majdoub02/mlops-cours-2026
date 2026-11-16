"""Télécharge IBM HR Analytics et écrit le CSV décrit par dataset.yaml (raw_path).

Le fichier source est vérifié par son MD5 : toute modification de la source est détectée.
Colonnes écrites : l'identifiant (params.yaml > prepare.id_column) + celles du contrat.
Les colonnes constantes (EmployeeCount, Over18, StandardHours) sont écartées.
"""

import hashlib
import io
import urllib.request
from pathlib import Path

import pandas as pd
import yaml

from src.dataset_config import load_config

SOURCE_URL = (
    "https://raw.githubusercontent.com/majdoub02/ibm-hr-data/main/"
    "WA_Fn-UseC_-HR-Employee-Attrition.csv"
)
EXPECTED_MD5 = "f82da769b584928fe24e9f7885ad09d5"


def main() -> None:
    cfg = load_config()
    id_col = yaml.safe_load(Path("params.yaml").read_text(encoding="utf-8"))["prepare"][
        "id_column"
    ]

    with urllib.request.urlopen(SOURCE_URL, timeout=60) as response:
        data = response.read()
    md5 = hashlib.md5(data).hexdigest()
    if md5 != EXPECTED_MD5:
        raise SystemExit(f"MD5 inattendu : {md5} (attendu {EXPECTED_MD5}). Source modifiée ?")

    df = pd.read_csv(io.BytesIO(data), encoding="utf-8-sig")
    df[cfg.numeric] = df[cfg.numeric].apply(pd.to_numeric, errors="raise")
    cfg.validate_columns(df[cfg.columns])

    out = df[[id_col, *cfg.columns]]
    Path(cfg.raw_path).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(cfg.raw_path, index=False)
    rate = (df[cfg.target] == cfg.positive_class).mean()
    print(f"{len(out)} lignes -> {cfg.raw_path} · classe '{cfg.positive_class}' : {rate:.0%}")


if __name__ == "__main__":
    main()
