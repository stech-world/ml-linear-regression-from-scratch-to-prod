"""Chiamata di prova all'API (smoke test dopo ogni deploy).

    python scripts/invoke_api.py --url <api_url> --api-key <chiave>
    (con il Makefile: make invoke ENV=dev)

Verifica tre casi: richiesta valida (200), input non valido (400), chiave mancante (403).
Se l'endpoint serverless è "spento" la prima richiesta può fallire per il cold start: in quel
caso lo script aspetta e riprova una volta.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SAMPLE = Path(__file__).with_name("sample_request.json")


def call(url: str, body: dict, api_key: str | None) -> tuple[int, dict, float]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["x-api-key"] = api_key
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status, payload = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, payload = exc.code, exc.read()
    elapsed_ms = (time.perf_counter() - started) * 1000
    try:
        return status, json.loads(payload), elapsed_ms
    except json.JSONDecodeError:
        return status, {"raw": payload.decode(errors="replace")}, elapsed_ms


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--api-key", required=True)
    args = parser.parse_args()

    ride = json.loads(SAMPLE.read_text())
    checks = [
        ("richiesta valida", ride, args.api_key, 200),
        ("input non valido", {**ride, "VendorID": 9, "amount_before_tip": -1}, args.api_key, 400),
        ("senza API key", ride, None, 403),
    ]
    failed = 0
    for label, body, key, expected in checks:
        status, payload, ms = call(args.url, body, key)
        if expected == 200 and status in (502, 503, 504):
            # Endpoint serverless "spento": la prima richiesta lo avvia (cold start, ~30 s)
            print(f"…   {label:<18} → {status} in {ms:.0f} ms: modello in avvio, riprovo tra 10 s")
            time.sleep(10)
            status, payload, ms = call(args.url, body, key)
        ok = status == expected
        failed += not ok
        print(f"{'OK ' if ok else 'KO '} {label:<18} → {status} in {ms:.0f} ms  {json.dumps(payload, ensure_ascii=False)}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
