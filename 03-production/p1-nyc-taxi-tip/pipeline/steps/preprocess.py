"""Step 1 della pipeline (SageMaker Processing): download → preparazione → pulizia → split.

Riusa le funzioni della sezione 02 (`src/data.py`), montate dallo step in
/opt/ml/processing/input/lib/src/.

Output (SageMaker li carica su S3 alla fine del job):
    /opt/ml/processing/raw/          copia completa del dataset originale (Parquet) → bucket raw
    /opt/ml/processing/train/        → bucket processed
    /opt/ml/processing/validation/
    /opt/ml/processing/test/
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# pyarrow serve per scrivere Parquet; il container sklearn potrebbe non averlo
try:
    import pyarrow  # noqa: F401
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "pyarrow>=16"])

import pandas as pd
from sklearn.model_selection import train_test_split

sys.path.insert(0, "/opt/ml/processing/input/lib")
from src.data import HF_FILE, HF_REPO, clean_training_rows, prepare_dataset  # noqa: E402

BASE = Path("/opt/ml/processing")
HF_URL = f"https://huggingface.co/datasets/{HF_REPO}/resolve/main/{HF_FILE}"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--max-duration-min", type=int, default=180)
    p.add_argument("--drop-zero-tips", type=int, default=1)
    return p.parse_args()


def main() -> None:
    args = parse_args()

    print("download:", HF_URL)
    raw = pd.read_csv(HF_URL)
    raw_path = BASE / "raw" / "nyc-taxi-green-dec-2016.parquet"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw.to_parquet(raw_path, index=False)
    data_version = hashlib.sha256(raw_path.read_bytes()).hexdigest()[:12]
    print(f"righe grezze: {len(raw):,}  versione dati: {data_version}")

    # Stesse decisioni di pulizia della sezione 02 (01_eda §13)
    data, report = clean_training_rows(
        prepare_dataset(raw),
        drop_zero_tips=bool(args.drop_zero_tips),
        drop_duplicates=False,
        max_duration_min=args.max_duration_min,
    )
    print("righe rimosse:\n" + report.to_string())

    # Stesso split del notebook 02_modeling: 60 / 20 / 20
    trval, test = train_test_split(data, test_size=0.20, random_state=args.seed)
    train, val = train_test_split(trval, test_size=0.25, random_state=args.seed)

    for name, df in {"train": train, "validation": val, "test": test}.items():
        out = BASE / name
        out.mkdir(parents=True, exist_ok=True)
        df.to_parquet(out / f"{name}.parquet", index=False)
        print(f"{name}: {len(df):,} righe")

    # Tracciabilità: train.py copia queste informazioni in model_info.json
    data_info = {
        "source": f"{HF_REPO}/{HF_FILE}",
        "version_sha256": data_version,
        "rows_raw": len(raw),
        "rows_after_cleaning": len(data),
        "rows_removed": {k: int(v) for k, v in report.items()},
        "split": {"train": len(train), "validation": len(val), "test": len(test), "seed": args.seed},
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (BASE / "train" / "data_info.json").write_text(json.dumps(data_info, indent=2))


if __name__ == "__main__":
    main()
