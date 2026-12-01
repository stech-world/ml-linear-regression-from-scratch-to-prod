"""Test locali: girano senza AWS, prima di ogni deploy (`make test`).

Coprono il codice che finisce nei container e nella Lambda:
  - schema.py      validazione dell'input
  - train.py       training su un campione + artefatto autosufficiente (modello + codice)
  - inference.py   handler dell'endpoint caricati SOLO dall'artefatto (come fa SageMaker)
  - handler.py     Lambda con un finto client SageMaker
  - monitoring.py  baseline e PSI
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

PROJECT = Path(__file__).resolve().parents[1]
SRC = PROJECT / "src"
SECTION02 = PROJECT.parents[1] / "02-sklearn" / "p1-nyc-taxi-tip"
RAW = SECTION02 / "data" / "raw" / "nyc-taxi-green-dec-2016.parquet"
SAMPLE_REQUEST = json.loads((PROJECT / "scripts" / "sample_request.json").read_text())

sys.path[:0] = [str(SRC), str(SECTION02)]
schema = importlib.import_module("schema")
monitoring = importlib.import_module("monitoring")


# --------------------------------------------------------------------------- schema
def test_valid_request_has_no_errors():
    assert schema.validate(SAMPLE_REQUEST) == []


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"VendorID": 7}, "VendorID: valore 7 non ammesso"),
        ({"amount_before_tip": 0}, "amount_before_tip: 0 è sotto il minimo"),
        ({"lpep_pickup_datetime_hour": 24}, "lpep_pickup_datetime_hour: 24 è sopra il massimo"),
        ({"passenger_count": 1.5}, "passenger_count: deve essere un intero"),
        ({"trip_type": True}, "trip_type: deve essere un numero"),
        ({"tolls_amount": "0"}, "tolls_amount: deve essere un numero"),
        ({"colore_taxi": "verde"}, "colore_taxi: campo non previsto"),
        ({"lpep_dropoff_datetime_hour": 0}, "la discesa"),
    ],
)
def test_invalid_requests(change, expected):
    errors = schema.validate({**SAMPLE_REQUEST, **change})
    assert any(expected in e for e in errors), errors


def test_missing_field_and_wrong_body():
    payload = dict(SAMPLE_REQUEST)
    del payload["RatecodeID"]
    assert "RatecodeID: campo obbligatorio mancante" in schema.validate(payload)
    assert schema.validate([SAMPLE_REQUEST]) != []


def test_month_wrap_is_a_valid_ride():
    ride = {**SAMPLE_REQUEST, "lpep_pickup_datetime_day": 31, "lpep_pickup_datetime_hour": 23,
            "lpep_dropoff_datetime_day": 1, "lpep_dropoff_datetime_hour": 0}
    assert schema.validate(ride) == []


# --------------------------------------------------------------------------- training + inference
@pytest.fixture(scope="session")
def model_dir(tmp_path_factory) -> Path:
    if not RAW.exists():
        pytest.skip(f"dataset locale assente: {RAW} (eseguire i notebook della sezione 02)")
    from src.data import clean_training_rows, prepare_dataset

    base = tmp_path_factory.mktemp("sm")
    data, _ = clean_training_rows(prepare_dataset(pd.read_parquet(RAW).sample(30_000, random_state=0)))
    for name, part in {"train": data.iloc[:20_000], "validation": data.iloc[20_000:]}.items():
        (base / name).mkdir()
        part.to_parquet(base / name / f"{name}.parquet", index=False)

    out = base / "model"
    subprocess.run(
        [sys.executable, str(SRC / "train.py"), "--train", str(base / "train"),
         "--validation", str(base / "validation"), "--model-dir", str(out)],
        check=True, env={**os.environ, "PYTHONPATH": str(SECTION02)},
    )
    return out


def test_training_produces_self_contained_artifact(model_dir):
    for name in ["model.joblib", "model_info.json", "baseline.json", "code/inference.py",
                 "code/schema.py", "code/monitoring.py", "code/src/pipeline.py"]:
        assert (model_dir / name).exists(), name
    info = json.loads((model_dir / "model_info.json").read_text())
    assert info["validation"]["rmse"] < 2.8  # deve battere nettamente la baseline (media ≈ 2.8)


def run_handlers(model_dir: Path, body: str, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    """Esegue gli handler in un processo pulito, con SOLO model_dir/code nel path (come l'endpoint)."""
    script = (
        "import sys, json; sys.path.insert(0, sys.argv[1] + '/code');"
        "import inference as h;"
        "m = h.model_fn(sys.argv[1]);"
        "body, ct = h.output_fn(h.predict_fn(h.input_fn(sys.argv[2], 'application/json'), m), 'application/json');"
        "print(body)"
    )
    clean_env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"} | (extra_env or {})
    return subprocess.run([sys.executable, "-c", script, str(model_dir), body],
                          capture_output=True, text=True, env=clean_env, cwd=model_dir.parent)


def test_inference_handlers(model_dir):
    result = run_handlers(model_dir, json.dumps(SAMPLE_REQUEST), {"MODEL_VERSION": "42"})
    assert result.returncode == 0, result.stderr
    response = json.loads(result.stdout)
    assert set(response) == {"suggested_tip", "model_version"}
    assert response["model_version"] == "42"
    assert 0 <= response["suggested_tip"] < 20


def test_inference_rejects_invalid_input(model_dir):
    result = run_handlers(model_dir, json.dumps({**SAMPLE_REQUEST, "VendorID": 9}))
    assert result.returncode != 0
    assert "VendorID: valore 9 non ammesso" in result.stderr


# --------------------------------------------------------------------------- monitoring
def test_no_drift_on_training_like_data_and_drift_on_shift(model_dir):
    import joblib
    from src.pipeline import INPUT_FIELDS, add_features
    from src.data import prepare_dataset

    baseline = json.loads((model_dir / "baseline.json").read_text())
    model = joblib.load(model_dir / "model.joblib")
    sample = prepare_dataset(pd.read_parquet(RAW).sample(5_000, random_state=1))[INPUT_FIELDS]
    sample = sample[sample["amount_before_tip"] > 0]

    same = monitoring.compare(baseline, add_features(sample), model.predict(sample))
    assert same["drifted_features"] == [], same["psi"]

    shifted = sample.assign(amount_before_tip=sample["amount_before_tip"] * 3)
    drift = monitoring.compare(baseline, add_features(shifted), model.predict(shifted))
    assert "amount_before_tip" in drift["drifted_features"]
    assert "suggested_tip" in drift["drifted_features"]


# --------------------------------------------------------------------------- lambda
class FakeBody:
    def __init__(self, payload: dict):
        self.payload = payload

    def read(self) -> bytes:
        return json.dumps(self.payload).encode()


class FakeRuntime:
    def __init__(self, error=None):
        self.error, self.calls = error, []

    def invoke_endpoint(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return {"Body": FakeBody({"suggested_tip": 2.5, "model_version": "3"})}


@pytest.fixture
def lambda_handler(monkeypatch):
    monkeypatch.setenv("ENDPOINT_NAME", "test-endpoint")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-1")
    sys.path.insert(0, str(SRC / "lambda"))
    module = importlib.import_module("handler")
    yield module
    sys.path.remove(str(SRC / "lambda"))


def test_lambda_ok(lambda_handler, monkeypatch):
    fake = FakeRuntime()
    monkeypatch.setattr(lambda_handler, "runtime", fake)
    response = lambda_handler.handler({"body": json.dumps(SAMPLE_REQUEST)}, None)
    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"suggested_tip": 2.5, "model_version": "3"}
    assert fake.calls[0]["EndpointName"] == "test-endpoint"


def test_lambda_rejects_invalid_input_without_calling_the_model(lambda_handler, monkeypatch):
    fake = FakeRuntime()
    monkeypatch.setattr(lambda_handler, "runtime", fake)
    bad_json = lambda_handler.handler({"body": "{non json"}, None)
    bad_field = lambda_handler.handler({"body": json.dumps({**SAMPLE_REQUEST, "RatecodeID": 99})}, None)
    assert bad_json["statusCode"] == 400 and bad_field["statusCode"] == 400
    assert json.loads(bad_field["body"])["error"] == "invalid_input"
    assert fake.calls == []


def test_lambda_maps_model_errors_to_502(lambda_handler, monkeypatch):
    from botocore.exceptions import ClientError

    error = ClientError({"Error": {"Code": "ModelError", "Message": "boom"}}, "InvokeEndpoint")
    monkeypatch.setattr(lambda_handler, "runtime", FakeRuntime(error))
    response = lambda_handler.handler({"body": json.dumps(SAMPLE_REQUEST)}, None)
    assert response["statusCode"] == 502


# --------------------------------------------------------------------------- load test
def test_load_test_rides_are_always_valid():
    sys.path.insert(0, str(PROJECT / "scripts"))
    rides = importlib.import_module("rides")
    for _ in range(2_000):
        ride = rides.random_ride()
        assert schema.validate(ride) == [], ride
