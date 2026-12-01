"""Generatore di corse casuali ma sempre valide per il load test (senza dipendenze da locust)."""

from __future__ import annotations

import json
import random
from pathlib import Path

SAMPLE = json.loads(Path(__file__).with_name("sample_request.json").read_text())


def random_ride() -> dict:
    """Corsa plausibile e sempre valida: varia importo, durata, orario e passeggeri."""
    day = random.randint(1, 30)
    hour = random.randint(0, 22)
    minute = random.randint(0, 59)
    end = hour * 60 + minute + random.randint(3, 50)  # al massimo 23:49: la discesa resta nello stesso giorno
    return {
        **SAMPLE,
        "VendorID": random.choice([0, 1]),
        "passenger_count": random.choice([1, 1, 1, 2, 3, 5]),
        "extra": random.choice([0, 1, 2]),
        "amount_before_tip": round(random.uniform(4, 60), 2),
        "tolls_amount": random.choice([0.0] * 9 + [5.54]),
        "lpep_pickup_datetime_day": day,
        "lpep_pickup_datetime_hour": hour,
        "lpep_pickup_datetime_minute": minute,
        "lpep_dropoff_datetime_day": day,
        "lpep_dropoff_datetime_hour": end // 60,
        "lpep_dropoff_datetime_minute": end % 60,
    }
