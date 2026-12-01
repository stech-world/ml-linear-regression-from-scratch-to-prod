"""Handler dell'endpoint SageMaker (container prebuilt scikit-learn).

Il container chiama in sequenza, per ogni richiesta:
    model_fn (una volta all'avvio) → input_fn → predict_fn → output_fn

Contratto:
    richiesta  application/json, un oggetto con i 16 campi di `schema.SCHEMA`
    risposta   {"suggested_tip": float, "model_version": str}

Questo file vive in /opt/ml/model/code/ insieme a schema.py e al pacchetto src/
(li copia train.py dentro l'artefatto del modello).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Il container può caricare questo file da /opt/ml/model/code o da una sua copia installata con pip:
# in entrambi i casi schema.py e il pacchetto src/ (necessario per de-serializzare il modello)
# devono essere importabili.
for _dir in (Path(__file__).resolve().parent, Path("/opt/ml/model/code")):
    if _dir.is_dir() and str(_dir) not in sys.path:
        sys.path.insert(0, str(_dir))

import joblib  # noqa: E402
import pandas as pd  # noqa: E402

from schema import FIELDS, validate  # noqa: E402


class InvalidInput(ValueError):
    pass


def model_fn(model_dir: str) -> dict:
    model_dir = Path(model_dir)
    code_dir = str(model_dir / "code")
    if code_dir not in sys.path:
        sys.path.insert(0, code_dir)
    info = json.loads((model_dir / "model_info.json").read_text())
    return {
        "model": joblib.load(model_dir / "model.joblib"),
        # MODEL_VERSION = versione nel Model Registry, impostata da Terraform sull'endpoint.
        # Se manca (es. test locale) si usa il nome del training job che ha prodotto il modello.
        "version": os.environ.get("MODEL_VERSION") or info["training_job_name"],
    }


def input_fn(request_body, content_type: str) -> pd.DataFrame:
    if not content_type or not content_type.startswith("application/json"):
        raise InvalidInput(f"content type non supportato: {content_type} (usare application/json)")
    if isinstance(request_body, (bytes, bytearray)):
        request_body = request_body.decode("utf-8")
    try:
        payload = json.loads(request_body)
    except json.JSONDecodeError as exc:
        raise InvalidInput(f"JSON non valido: {exc}") from exc

    errors = validate(payload)
    if errors:
        raise InvalidInput("input non valido: " + "; ".join(errors))
    return pd.DataFrame([payload], columns=FIELDS)


def predict_fn(data: pd.DataFrame, model: dict) -> dict:
    tip = float(model["model"].predict(data)[0])
    # Il modello lineare può stimare valori negativi su corse molto piccole: una mancia è >= 0
    return {"suggested_tip": round(max(tip, 0.0), 2), "model_version": str(model["version"])}


def output_fn(prediction: dict, accept: str):
    return json.dumps(prediction), "application/json"
