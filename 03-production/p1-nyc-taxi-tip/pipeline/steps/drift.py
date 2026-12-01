"""Controllo giornaliero di data quality / drift (SageMaker Processing, lanciato da EventBridge Scheduler).

1. Trova il modello in servizio sull'endpoint (endpoint → endpoint config → model → model package)
   e scarica il suo artefatto: contiene `baseline.json` e il codice (`monitoring.py`, `src/`).
2. Legge le richieste e le risposte catturate dall'endpoint (data capture) nelle ultime N ore.
3. Calcola il PSI di ogni feature rispetto alla baseline del training.
4. Scrive il report su S3 e pubblica le metriche su CloudWatch
   (l'allarme su `DriftedFeatures > 0` manda una mail via SNS).

Formato di una riga di data capture (JSON Lines):
    {"captureData": {"endpointInput": {"data": "...", "encoding": "JSON"},
                     "endpointOutput": {"data": "...", "encoding": "JSON"}},
     "eventMetadata": {"inferenceTime": "..."}}
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import boto3
import pandas as pd

MODEL_DIR = Path("/tmp/model")
VARIANT = "AllTraffic"

sm = boto3.client("sagemaker")
s3 = boto3.client("s3")
cloudwatch = boto3.client("cloudwatch")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--endpoint-name", required=True)
    p.add_argument("--capture-uri", required=True, help="s3://bucket/prefix configurato nel data capture")
    p.add_argument("--report-uri", required=True, help="s3://bucket/prefix dove scrivere i report")
    p.add_argument("--metric-namespace", required=True)
    p.add_argument("--lookback-hours", type=int, default=24)
    p.add_argument("--psi-threshold", type=float, default=0.2)
    p.add_argument("--min-records", type=int, default=200)
    return p.parse_args()


def split_s3(uri: str) -> tuple[str, str]:
    u = urlparse(uri)
    return u.netloc, u.path.lstrip("/")


def download_deployed_model(endpoint_name: str) -> str:
    endpoint = sm.describe_endpoint(EndpointName=endpoint_name)
    config = sm.describe_endpoint_config(EndpointConfigName=endpoint["EndpointConfigName"])
    model = sm.describe_model(ModelName=config["ProductionVariants"][0]["ModelName"])
    package_arn = model["PrimaryContainer"]["ModelPackageName"]
    package = sm.describe_model_package(ModelPackageName=package_arn)
    model_data = package["InferenceSpecification"]["Containers"][0]["ModelDataUrl"]
    print("modello in servizio:", package_arn)

    bucket, key = split_s3(model_data)
    s3.download_file(bucket, key, "/tmp/model.tar.gz")
    with tarfile.open("/tmp/model.tar.gz") as tar:
        tar.extractall(MODEL_DIR)
    return package_arn


def decode(capture: dict) -> dict:
    data = capture["data"]
    if capture.get("encoding") == "BASE64":
        data = base64.b64decode(data).decode("utf-8")
    return json.loads(data)


def read_captured(capture_uri: str, endpoint_name: str, hours: int) -> tuple[pd.DataFrame, list[float]]:
    """Legge i file di data capture delle ultime `hours` ore (layout: .../AAAA/MM/GG/HH/*.jsonl)."""
    bucket, prefix = split_s3(capture_uri)
    now = datetime.now(timezone.utc)
    paginator = s3.get_paginator("list_objects_v2")
    inputs, predictions = [], []

    for h in range(hours):
        hour = now - timedelta(hours=h + 1)
        hour_prefix = f"{prefix.rstrip('/')}/{endpoint_name}/{VARIANT}/{hour:%Y/%m/%d/%H}/"
        for page in paginator.paginate(Bucket=bucket, Prefix=hour_prefix):
            for obj in page.get("Contents", []):
                body = s3.get_object(Bucket=bucket, Key=obj["Key"])["Body"].read().decode("utf-8")
                for line in body.splitlines():
                    if not line.strip():
                        continue
                    record = json.loads(line)["captureData"]
                    try:
                        request = decode(record["endpointInput"])
                        tip = float(decode(record["endpointOutput"])["suggested_tip"])
                    except (KeyError, ValueError, TypeError):
                        continue  # richieste rifiutate dall'endpoint: non hanno una previsione
                    inputs.append(request)
                    predictions.append(tip)
    return pd.DataFrame(inputs), predictions


def put_metrics(namespace: str, endpoint_name: str, values: dict[str, float]) -> None:
    cloudwatch.put_metric_data(
        Namespace=namespace,
        MetricData=[
            {
                "MetricName": name,
                "Dimensions": [{"Name": "EndpointName", "Value": endpoint_name}],
                "Value": float(value),
                "Unit": "Count" if name != "MaxPSI" else "None",
            }
            for name, value in values.items()
        ],
    )


def main() -> None:
    args = parse_args()
    package_arn = download_deployed_model(args.endpoint_name)

    sys.path.insert(0, str(MODEL_DIR / "code"))
    from monitoring import compare
    from src.pipeline import add_features

    baseline = json.loads((MODEL_DIR / "baseline.json").read_text())
    inputs, predictions = read_captured(args.capture_uri, args.endpoint_name, args.lookback_hours)
    print(f"record catturati nelle ultime {args.lookback_hours} ore: {len(inputs):,}")

    report = {
        "endpoint": args.endpoint_name,
        "model_package": package_arn,
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "lookback_hours": args.lookback_hours,
        "records": len(inputs),
    }
    metrics = {"RecordsAnalyzed": len(inputs)}

    if len(inputs) < args.min_records:
        report["status"] = f"dati insufficienti (< {args.min_records} record): confronto non eseguito"
    else:
        result = compare(baseline, add_features(inputs), predictions, threshold=args.psi_threshold)
        report.update(status="ok", **result)
        metrics.update(DriftedFeatures=len(result["drifted_features"]), MaxPSI=result["max_psi"])
        print("PSI per feature:", json.dumps(result["psi"], indent=2))
        print("feature con drift:", result["drifted_features"] or "nessuna")

    put_metrics(args.metric_namespace, args.endpoint_name, metrics)

    bucket, prefix = split_s3(args.report_uri)
    key = f"{prefix.rstrip('/')}/date={datetime.now(timezone.utc):%Y-%m-%d}/report.json"
    s3.put_object(Bucket=bucket, Key=key, Body=json.dumps(report, indent=2).encode("utf-8"))
    print(f"report: s3://{bucket}/{key}")


if __name__ == "__main__":
    main()
