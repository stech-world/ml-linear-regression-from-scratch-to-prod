"""Data quality / drift: confronto tra la distribuzione del training e quella del traffico reale.

Sostituisce SageMaker Model Monitor (non più disponibile per i nuovi clienti AWS) con
una logica volutamente semplice:

  - in training (`train.py`) si salva `baseline.json` dentro l'artefatto del modello:
    per ogni feature le proporzioni per bin (numeriche) o per categoria (categoriche);
  - ogni giorno il job di drift (`pipeline/steps/drift.py`) ricalcola le stesse proporzioni
    sulle richieste catturate dall'endpoint e le confronta con il PSI.

PSI (Population Stability Index) = Σ (attuale − baseline) · ln(attuale / baseline).
Regola pratica diffusa: < 0,1 stabile · 0,1–0,2 da tenere d'occhio · > 0,2 drift.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

N_BINS = 10
EPS = 1e-4  # evita log(0) quando un bin è vuoto
PREDICTION = "suggested_tip"


def _numeric_profile(values: pd.Series) -> dict:
    # Bordi interni = decili del training: i bin hanno ~10% dei dati ciascuno
    edges = np.unique(np.nanquantile(values.astype(float), np.linspace(0, 1, N_BINS + 1)[1:-1]))
    return {"edges": edges.tolist(), "proportions": _bin_proportions(values, edges)}


def _bin_proportions(values: pd.Series, edges) -> list[float]:
    idx = np.searchsorted(np.asarray(edges, dtype=float), values.astype(float).to_numpy(), side="right")
    counts = np.bincount(idx, minlength=len(edges) + 1)
    return (counts / max(counts.sum(), 1)).tolist()


def _categorical_proportions(values: pd.Series) -> dict[str, float]:
    return {str(k): float(v) for k, v in values.astype(str).value_counts(normalize=True).items()}


def build_baseline(features: pd.DataFrame, predictions, numeric: list[str], categorical: list[str]) -> dict:
    """`features`: output di `add_features` sul train. `predictions`: mance previste sul train."""
    return {
        "n_rows": int(len(features)),
        "numeric": {
            **{col: _numeric_profile(features[col]) for col in numeric},
            PREDICTION: _numeric_profile(pd.Series(predictions)),
        },
        "categorical": {col: {"proportions": _categorical_proportions(features[col])} for col in categorical},
    }


def psi(baseline: list[float], current: list[float]) -> float:
    b = np.clip(np.asarray(baseline, dtype=float), EPS, None)
    c = np.clip(np.asarray(current, dtype=float), EPS, None)
    return float(np.sum((c - b) * np.log(c / b)))


def compare(baseline: dict, features: pd.DataFrame, predictions, threshold: float = 0.2) -> dict:
    """Confronta i dati attuali con la baseline. Restituisce il PSI per feature."""
    current = features.copy()
    current[PREDICTION] = np.asarray(predictions, dtype=float)

    results = {}
    for col, prof in baseline["numeric"].items():
        results[col] = psi(prof["proportions"], _bin_proportions(current[col], prof["edges"]))

    for col, prof in baseline["categorical"].items():
        base = prof["proportions"]
        cur = _categorical_proportions(current[col])
        # Le categorie mai viste in training finiscono in un bin "altro" (baseline = 0)
        base_vec = list(base.values()) + [0.0]
        cur_vec = [cur.get(k, 0.0) for k in base] + [sum(v for k, v in cur.items() if k not in base)]
        results[col] = psi(base_vec, cur_vec)

    drifted = sorted(col for col, value in results.items() if value > threshold)
    return {
        "n_rows": int(len(current)),
        "threshold": threshold,
        "psi": {k: round(v, 4) for k, v in sorted(results.items())},
        "drifted_features": drifted,
        "max_psi": round(max(results.values()), 4) if results else 0.0,
    }
