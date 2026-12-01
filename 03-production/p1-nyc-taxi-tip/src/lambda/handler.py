"""Lambda dietro API Gateway: valida la richiesta e chiama l'endpoint SageMaker.

    POST /tip   (header x-api-key obbligatorio, controllato da API Gateway)
    body: oggetto JSON con i campi della corsa (vedi schema.py)

Risposte:
    200 {"suggested_tip": 2.35, "model_version": "3"}
    400 {"error": "invalid_input", "details": [...]}     input non valido
    502 {"error": "model_error", ...}                    l'endpoint ha restituito un errore
    503 {"error": "unavailable", ...}                    endpoint sovraccarico / non raggiungibile

Il pacchetto della Lambda contiene questo file + schema.py (stessa validazione dell'endpoint).
"""

from __future__ import annotations

import json
import logging
import os
import time

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from schema import validate

ENDPOINT_NAME = os.environ["ENDPOINT_NAME"]
INVOKE_TIMEOUT_S = float(os.environ.get("INVOKE_TIMEOUT_S", "3"))
# Endpoint a istanze: 2 tentativi brevi. Serverless: 1 tentativo lungo, perché un nuovo tentativo
# durante l'avvio a freddo non accelera nulla e farebbe solo scadere il timeout della Lambda.
INVOKE_MAX_ATTEMPTS = int(os.environ.get("INVOKE_MAX_ATTEMPTS", "2"))

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Client creato una volta sola, fuori dall'handler: viene riusato tra invocazioni "calde".
runtime = boto3.client(
    "sagemaker-runtime",
    config=Config(
        connect_timeout=2,
        read_timeout=INVOKE_TIMEOUT_S,
        retries={"max_attempts": INVOKE_MAX_ATTEMPTS, "mode": "standard"},
    ),
)

THROTTLING_CODES = {"ThrottlingException", "ServiceUnavailable", "InternalFailure"}


def _response(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def handler(event, context):
    try:
        payload = json.loads(event.get("body") or "")
    except (json.JSONDecodeError, TypeError):
        return _response(400, {"error": "invalid_json", "message": "il body deve essere JSON valido"})

    errors = validate(payload)
    if errors:
        return _response(400, {"error": "invalid_input", "details": errors})

    started = time.perf_counter()
    try:
        result = runtime.invoke_endpoint(
            EndpointName=ENDPOINT_NAME,
            ContentType="application/json",
            Accept="application/json",
            Body=json.dumps(payload),
        )
        body = json.loads(result["Body"].read())
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        logger.error(json.dumps({"event": "invoke_error", "code": code, "message": str(exc)}))
        if code in THROTTLING_CODES:
            return _response(503, {"error": "unavailable", "message": "servizio momentaneamente non disponibile"})
        return _response(502, {"error": "model_error", "message": "errore del modello"})
    except BotoCoreError as exc:  # timeout (es. avvio a freddo del serverless), problemi di rete
        logger.error(json.dumps({"event": "invoke_error", "code": type(exc).__name__, "message": str(exc)}))
        return _response(503, {
            "error": "unavailable",
            "message": "modello in avvio o non raggiungibile, riprovare tra qualche secondo",
        })

    logger.info(json.dumps({
        "event": "prediction",
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        "model_version": body.get("model_version"),
        "suggested_tip": body.get("suggested_tip"),
    }))
    return _response(200, body)
