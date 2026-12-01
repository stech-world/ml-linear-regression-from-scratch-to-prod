"""Scenario del load test: ogni utente simulato è un tablet che invia 1 richiesta al secondo.

50 utenti × 1 richiesta/s = 50 richieste/s. Si lancia da scripts/load_test.py.
Variabili d'ambiente: API_KEY (obbligatoria), API_PATH (default /tip).
"""

from __future__ import annotations

import os

from locust import HttpUser, constant_throughput, task
from rides import random_ride

API_KEY = os.environ["API_KEY"]
API_PATH = os.environ.get("API_PATH", "/tip")


class Tablet(HttpUser):
    wait_time = constant_throughput(1)  # 1 richiesta/s per utente

    @task
    def suggest_tip(self):
        with self.client.post(
            API_PATH, json=random_ride(), headers={"x-api-key": API_KEY}, name="POST /tip", catch_response=True
        ) as response:
            if response.status_code != 200:
                response.failure(f"HTTP {response.status_code}: {response.text[:200]}")
            elif "suggested_tip" not in response.json():
                response.failure("risposta senza suggested_tip")
