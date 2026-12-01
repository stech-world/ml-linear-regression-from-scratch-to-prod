"""Caricamento e preparazione dei dati di P1 (mancia taxi NYC).

Serve solo offline (notebook e training): in produzione l'API riceve già
i campi nel formato prodotto da `prepare_dataset`.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from .pipeline import INPUT_FIELDS, TARGET, add_features

HF_REPO = "inria-soda/tabular-benchmark"
HF_FILE = "reg_cat/nyc-taxi-green-dec-2016.csv"
RAW_TARGET = "tip_amount"  # nel benchmark è log1p(mancia in $)


def load_raw(raw_path: Path) -> pd.DataFrame:
    """Legge la copia locale in Parquet; se manca la scarica da Hugging Face e la salva."""
    raw_path = Path(raw_path)
    if raw_path.exists():
        return pd.read_parquet(raw_path)

    from datasets import load_dataset

    df = load_dataset(HF_REPO, data_files=HF_FILE, split="train").to_pandas()
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(raw_path, index=False)
    return df


def file_fingerprint(path: Path) -> str:
    """Hash SHA-256 (primi 12 caratteri) del file: identifica la versione dei dati usata."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def prepare_dataset(raw: pd.DataFrame) -> pd.DataFrame:
    """Porta il dataset del benchmark nel formato dell'input API + target in $.

    - `tip_usd` = expm1(tip_amount): il benchmark ha già applicato log1p al target.
    - `amount_before_tip` = total_amount - mancia: `total_amount` contiene la mancia
      (leakage), quindi viene sostituito e non passa al modello.
    """
    df = raw.copy()
    df[TARGET] = np.expm1(df[RAW_TARGET]).round(2)
    df["amount_before_tip"] = (df["total_amount"] - df[TARGET]).round(2)
    return df[INPUT_FIELDS + [TARGET]]


def clean_training_rows(
    df: pd.DataFrame,
    drop_zero_tips: bool = True,
    drop_duplicates: bool = False,
    max_duration_min: int = 180,
) -> tuple[pd.DataFrame, pd.Series]:
    """Rimuove le righe che non rappresentano corse valide (decisioni di 01_eda §13).

    Restituisce il DataFrame pulito e un report con le righe colpite da ogni regola.
    """
    duration = add_features(df)["duration_min"]
    rules = {
        "amount_before_tip <= 0": df["amount_before_tip"] <= 0,
        "tip_usd < 0": df[TARGET] < 0,
        "durata <= 0": duration <= 0,
        f"durata > {max_duration_min}": duration > max_duration_min,
    }
    if drop_zero_tips:
        rules["tip_usd = 0"] = df[TARGET] == 0
    if drop_duplicates:
        rules["duplicati"] = df.duplicated()

    to_drop = pd.concat(rules, axis=1).any(axis=1)
    report = pd.Series({name: int(mask.sum()) for name, mask in rules.items()})
    report["TOTALE rimosse"] = int(to_drop.sum())
    return df.loc[~to_drop].reset_index(drop=True), report
