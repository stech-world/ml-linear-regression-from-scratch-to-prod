"""Step 3 della pipeline (SageMaker Processing): valuta il modello sul test set.

Input:
    /opt/ml/processing/model/model.tar.gz   artefatto del training
    /opt/ml/processing/test/*.parquet

Output:
    /opt/ml/processing/evaluation/evaluation.json
        - letto dalla ConditionStep (regression_metrics.rmse.value <= soglia)
        - allegato alla versione nel Model Registry (visibile in SageMaker Studio)
"""

from __future__ import annotations

import json
import subprocess
import sys
import tarfile
from pathlib import Path

try:
    import pyarrow  # noqa: F401
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "pyarrow>=16"])

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

BASE = Path("/opt/ml/processing")
MODEL_DIR = Path("/tmp/model")


def metrics(y_true, y_pred) -> dict:
    return {
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "r2": float(r2_score(y_true, y_pred)),
    }


def main() -> None:
    with tarfile.open(BASE / "model" / "model.tar.gz") as tar:
        tar.extractall(MODEL_DIR)
    # Il codice incluso nell'artefatto (src/pipeline.py) serve per de-serializzare il modello
    sys.path.insert(0, str(MODEL_DIR / "code"))
    from src.pipeline import INPUT_FIELDS, TARGET

    model = joblib.load(MODEL_DIR / "model.joblib")
    test = pd.concat([pd.read_parquet(f) for f in sorted((BASE / "test").glob("*.parquet"))])

    m = metrics(test[TARGET], model.predict(test[INPUT_FIELDS]))
    rule_20 = metrics(test[TARGET], 0.20 * test["amount_before_tip"])  # alternativa "senza modello"
    print(f"test: modello {m} | regola 20% {rule_20}")

    report = {
        # Formato "regression_metrics" riconosciuto dal Model Registry
        "regression_metrics": {name: {"value": value} for name, value in m.items()},
        "baselines": {"rule_20pct": rule_20},
        "test_rows": int(len(test)),
    }
    out = BASE / "evaluation"
    out.mkdir(parents=True, exist_ok=True)
    (out / "evaluation.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
