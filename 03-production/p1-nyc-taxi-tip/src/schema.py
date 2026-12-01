"""Schema della richiesta API (definito in 02-sklearn/p1 · 01_eda §12).

Unica fonte di verità per la validazione, usata in DUE punti:
  - Lambda (`lambda/handler.py`): rifiuta subito gli input non validi con un 400 chiaro;
  - endpoint (`inference.py`): seconda difesa, se qualcuno chiama l'endpoint direttamente.

Solo libreria standard: deve girare nella Lambda senza dipendenze.

I range sono limiti di DOMINIO (ora 0-23, importo > 0...), non i quantili empirici:
valori estremi ma plausibili vengono accettati e poi limitati dal `QuantileClipper`
della pipeline.
"""

from __future__ import annotations

import math

# I codici delle categoriche sono quelli del dataset del benchmark (label encoding 0..k-1).
SCHEMA: dict[str, dict] = {
    "VendorID": {"type": "int", "allowed": [0, 1]},
    "RatecodeID": {"type": "int", "allowed": [0, 1, 2, 3, 4]},
    "trip_type": {"type": "int", "allowed": [0, 1]},
    "store_and_fwd_flag": {"type": "int", "allowed": [0, 1]},
    "extra": {"type": "int", "allowed": [0, 1, 2, 3, 4]},
    "mta_tax": {"type": "int", "allowed": [0, 1, 2]},
    "improvement_surcharge": {"type": "int", "allowed": [0, 1, 2]},
    "passenger_count": {"type": "int", "min": 0, "max": 9},  # 0 = non inserito dal tassista
    "tolls_amount": {"type": "float", "min": 0.0, "max": 200.0},
    "amount_before_tip": {"type": "float", "min": 0.01, "max": 1000.0},
    "lpep_pickup_datetime_day": {"type": "int", "min": 1, "max": 31},
    "lpep_pickup_datetime_hour": {"type": "int", "min": 0, "max": 23},
    "lpep_pickup_datetime_minute": {"type": "int", "min": 0, "max": 59},
    "lpep_dropoff_datetime_day": {"type": "int", "min": 1, "max": 31},
    "lpep_dropoff_datetime_hour": {"type": "int", "min": 0, "max": 23},
    "lpep_dropoff_datetime_minute": {"type": "int", "min": 0, "max": 59},
}

FIELDS = list(SCHEMA)
MIN_PER_DAY = 24 * 60


def _check_field(name: str, value, rule: dict) -> str | None:
    # bool è una sottoclasse di int in Python: va escluso esplicitamente
    if isinstance(value, bool) or value is None:
        return f"{name}: deve essere un numero"
    if rule["type"] == "int" and not isinstance(value, int):
        return f"{name}: deve essere un intero"
    if rule["type"] == "float":
        if not isinstance(value, (int, float)):
            return f"{name}: deve essere un numero"
        if not math.isfinite(value):
            return f"{name}: deve essere un numero finito"
    if "allowed" in rule and value not in rule["allowed"]:
        return f"{name}: valore {value} non ammesso (ammessi: {rule['allowed']})"
    if "min" in rule and value < rule["min"]:
        return f"{name}: {value} è sotto il minimo {rule['min']}"
    if "max" in rule and value > rule["max"]:
        return f"{name}: {value} è sopra il massimo {rule['max']}"
    return None


def _duration_min(p: dict) -> int:
    """Stessa logica di `add_features` in pipeline.py (incluso il cambio di mese)."""
    def minutes(prefix: str) -> int:
        return (p[f"{prefix}_day"] - 1) * MIN_PER_DAY + p[f"{prefix}_hour"] * 60 + p[f"{prefix}_minute"]

    duration = minutes("lpep_dropoff_datetime") - minutes("lpep_pickup_datetime")
    if duration <= -20 * MIN_PER_DAY:  # drop-off nel mese successivo
        duration += 31 * MIN_PER_DAY
    return duration


def validate(payload) -> list[str]:
    """Restituisce la lista degli errori (vuota se la richiesta è valida)."""
    if not isinstance(payload, dict):
        return ["il body deve essere un oggetto JSON con i campi della corsa"]

    errors = [f"{name}: campo obbligatorio mancante" for name in FIELDS if name not in payload]
    errors += [f"{name}: campo non previsto" for name in payload if name not in SCHEMA]
    for name, rule in SCHEMA.items():
        if name in payload:
            error = _check_field(name, payload[name], rule)
            if error:
                errors.append(error)

    if not errors and _duration_min(payload) <= 0:
        errors.append("la discesa (lpep_dropoff_*) deve essere successiva alla salita (lpep_pickup_*)")
    return errors
