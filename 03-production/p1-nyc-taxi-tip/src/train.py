"""Training job SageMaker (container prebuilt scikit-learn, script mode).

Importa la STESSA `src/pipeline.py` della sezione 02: `pipeline/build_pipeline.py` la mette
nel pacchetto del codice accanto a questo file (cartella `src/`).

Input (canali SageMaker, scritti dallo step di preprocessing):
    /opt/ml/input/data/train/*.parquet
    /opt/ml/input/data/validation/*.parquet

Output in /opt/ml/model (SageMaker lo comprime in model.tar.gz):
    model.joblib       pipeline sklearn addestrata
    model_info.json    versione, metriche di validation, versione dei dati
    baseline.json      distribuzioni del train per il controllo del drift
    code/              inference.py + schema.py + monitoring.py + src/ → l'artefatto è autosufficiente:
                       l'endpoint carica il codice da qui (SAGEMAKER_SUBMIT_DIRECTORY=/opt/ml/model/code)

In locale (test):
    PYTHONPATH=../../02-sklearn/p1-nyc-taxi-tip python src/train.py \
        --train <dir> --validation <dir> --model-dir /tmp/model
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, r2_score, mean_squared_error

import src as section02
from monitoring import build_baseline
from src.pipeline import CATEGORICAL_FEATURES, INPUT_FIELDS, NUMERIC_FEATURES, TARGET, add_features, build_pipeline

HERE = Path(__file__).resolve().parent
# File copiati nell'artefatto per l'inferenza (niente requirements.txt: l'endpoint non deve installare nulla)
INFERENCE_CODE = ["inference.py", "schema.py", "monitoring.py"]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--regressor", choices=["linear", "ridge"], default="linear")
    p.add_argument("--alpha", type=float, default=1.0, help="solo per ridge")
    p.add_argument("--log-target", type=int, default=0, help="1 = TransformedTargetRegressor con log1p")
    p.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    p.add_argument("--train", default=os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
    p.add_argument("--validation", default=os.environ.get("SM_CHANNEL_VALIDATION", "/opt/ml/input/data/validation"))
    return p.parse_args()


def read_split(directory: str) -> pd.DataFrame:
    files = sorted(Path(directory).glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"nessun file parquet in {directory}")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def evaluate(y_true, y_pred) -> dict:
    return {
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "r2": float(r2_score(y_true, y_pred)),
    }


def copy_inference_code(model_dir: Path) -> None:
    code_dir = model_dir / "code"
    code_dir.mkdir(parents=True, exist_ok=True)
    for name in INFERENCE_CODE:
        shutil.copy(HERE / name, code_dir / name)
    # Il pacchetto `src` (pipeline.py della sezione 02) serve per de-serializzare il modello:
    # joblib salva i riferimenti a `src.pipeline.add_features` e `src.pipeline.QuantileClipper`.
    # Si copia da dove è stato importato (accanto a train.py nel container, sezione 02 in locale).
    shutil.copytree(
        Path(section02.__file__).parent, code_dir / "src",
        dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"),
    )


def main() -> None:
    args = parse_args()
    model_dir = Path(args.model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)

    train = read_split(args.train)
    val = read_split(args.validation)
    print(f"righe: train={len(train):,} validation={len(val):,}")

    regressor = LinearRegression() if args.regressor == "linear" else Ridge(alpha=args.alpha)
    model = build_pipeline(regressor, log_target=bool(args.log_target))
    model.fit(train[INPUT_FIELDS], train[TARGET])

    metrics = evaluate(val[TARGET], model.predict(val[INPUT_FIELDS]))
    # Formato letto dalle metric_definitions del training job (grafici nella console SageMaker)
    print(f"validation:rmse={metrics['rmse']:.4f};")
    print(f"validation:mae={metrics['mae']:.4f};")
    print(f"validation:r2={metrics['r2']:.4f};")

    joblib.dump(model, model_dir / "model.joblib")

    train_features = add_features(train[INPUT_FIELDS])
    baseline = build_baseline(
        train_features, model.predict(train[INPUT_FIELDS]), NUMERIC_FEATURES, CATEGORICAL_FEATURES
    )
    (model_dir / "baseline.json").write_text(json.dumps(baseline))

    data_info_path = Path(args.train) / "data_info.json"
    info = {
        "training_job_name": os.environ.get("TRAINING_JOB_NAME", "local"),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "regressor": args.regressor,
        "alpha": args.alpha if args.regressor == "ridge" else None,
        "log_target": bool(args.log_target),
        "validation": metrics,
        "rows": {"train": len(train), "validation": len(val)},
        "data": json.loads(data_info_path.read_text()) if data_info_path.exists() else None,
        "sklearn_version": sklearn.__version__,
    }
    (model_dir / "model_info.json").write_text(json.dumps(info, indent=2))

    copy_inference_code(model_dir)
    print("artefatti salvati in", model_dir)


if __name__ == "__main__":
    main()
