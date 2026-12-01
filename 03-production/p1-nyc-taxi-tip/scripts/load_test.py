"""Load test: 50 richieste/s per 5 minuti, poi confronto con gli SLO.

    python scripts/load_test.py --env prod --url <api_url> --api-key <chiave> --api-name <nome>
    (con il Makefile: make load-test ENV=prod)

Misura la latenza in due punti:
  - lato client (Locust): include la rete tra il tuo computer e AWS;
  - lato API (CloudWatch, metrica Latency di API Gateway): è quella su cui è definito lo SLO.

Stampa una tabella Markdown da incollare nel README e la salva in build/loadtest/.
"""

from __future__ import annotations

import argparse
import csv
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

from common import PROJECT, load_config, session

SLO_P95_MS = 200
SLO_ERROR_RATE = 0.01


def run_locust(url: str, api_key: str, users: int, duration: str, csv_prefix: str) -> None:
    host, _, path = url.rpartition("/")  # https://.../v1  +  tip
    env = {**os.environ, "API_KEY": api_key, "API_PATH": f"/{path}"}
    subprocess.run(
        [sys.executable, "-m", "locust", "-f", str(PROJECT / "scripts" / "locustfile.py"), "--headless",
         "--users", str(users), "--spawn-rate", "10", "--run-time", duration, "--host", host,
         "--csv", csv_prefix, "--only-summary"],
        check=False, env=env,
    )


def locust_summary(csv_prefix: str) -> dict:
    with open(f"{csv_prefix}_stats.csv", newline="") as f:
        row = next(r for r in csv.DictReader(f) if r["Name"] == "Aggregated")
    requests, failures = int(row["Request Count"]), int(row["Failure Count"])
    return {
        "requests": requests,
        "rps": float(row["Requests/s"]),
        "p50": float(row["50%"]),
        "p95": float(row["95%"]),
        "p99": float(row["99%"]),
        "error_rate": failures / requests if requests else 0.0,
    }


def cloudwatch_summary(cfg: dict, api_name: str, start: datetime, end: datetime) -> dict:
    cw = session(cfg).client("cloudwatch")
    # Un solo periodo che copre tutto il test → p95 sull'intera durata
    period = max(60, int((end - start).total_seconds()) // 60 * 60)
    common = dict(Namespace="AWS/ApiGateway", Dimensions=[{"Name": "ApiName", "Value": api_name}],
                  StartTime=start, EndTime=end, Period=period)

    def stat(metric: str, **kwargs) -> float | None:
        points = cw.get_metric_statistics(MetricName=metric, **common, **kwargs)["Datapoints"]
        if not points:
            return None
        point = points[0]
        return point.get("ExtendedStatistics", {}).get("p95", point.get("Sum"))

    count = stat("Count", Statistics=["Sum"]) or 0
    errors_5xx = stat("5XXError", Statistics=["Sum"]) or 0
    return {
        "p95_api": stat("Latency", ExtendedStatistics=["p95"]),
        "p95_integration": stat("IntegrationLatency", ExtendedStatistics=["p95"]),
        "count": count,
        "error_rate_5xx": errors_5xx / count if count else None,
    }


def ms(value: float | None) -> str:
    return "n/d" if value is None else f"{value:,.0f} ms"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", required=True, choices=["dev", "prod"])
    parser.add_argument("--url", required=True)
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--api-name", required=True)
    parser.add_argument("--users", type=int, default=50)
    parser.add_argument("--duration", default="5m")
    parser.add_argument("--cloudwatch-delay", type=int, default=180, help="attesa (s) perché le metriche arrivino")
    args = parser.parse_args()

    cfg = load_config(args.env)
    out_dir = PROJECT / "build" / "loadtest"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc)
    csv_prefix = str(out_dir / f"{args.env}-{stamp:%Y%m%d-%H%M%S}")

    start = datetime.now(timezone.utc)
    run_locust(args.url, args.api_key, args.users, args.duration, csv_prefix)
    end = datetime.now(timezone.utc)
    client = locust_summary(csv_prefix)

    print(f"\nattendo {args.cloudwatch_delay}s che le metriche arrivino su CloudWatch...")
    time.sleep(args.cloudwatch_delay)
    api = cloudwatch_summary(cfg, args.api_name, start - timedelta(minutes=1), end + timedelta(minutes=1))

    p95_ok = api["p95_api"] is not None and api["p95_api"] < SLO_P95_MS
    err = api["error_rate_5xx"] if api["error_rate_5xx"] is not None else client["error_rate"]
    serving = (
        f"{cfg['instance_type']}, auto scaling {cfg['min_instances']}-{cfg['max_instances']} istanze"
        if cfg["endpoint_mode"] == "instance" else f"serverless {cfg['serverless_memory_mb']} MB"
    )
    report = f"""### Load test {args.env} — {stamp:%Y-%m-%d %H:%M} UTC

{args.users} utenti × 1 richiesta/s per {args.duration} · endpoint {serving}

| Metrica | Valore | SLO |
|---|---|---|
| Richieste totali (Locust) | {client['requests']:,} | |
| Throughput medio | {client['rps']:.1f} req/s | 50 req/s |
| **Latenza p95 lato API** (CloudWatch `Latency`) | **{ms(api['p95_api'])}** | < {SLO_P95_MS} ms {'✅' if p95_ok else '❌'} |
| Latenza p95 integrazione (Lambda + endpoint) | {ms(api['p95_integration'])} | |
| Latenza p50 / p95 / p99 lato client (con la rete) | {client['p50']:,.0f} / {client['p95']:,.0f} / {client['p99']:,.0f} ms | |
| **Error rate** | **{err:.2%}** | < 1% {'✅' if err < SLO_ERROR_RATE else '❌'} |
"""
    print("\n" + report)
    (out_dir / f"{args.env}-{stamp:%Y%m%d-%H%M%S}.md").write_text(report)


if __name__ == "__main__":
    main()
