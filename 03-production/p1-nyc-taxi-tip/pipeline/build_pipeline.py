"""Genera le definizioni delle SageMaker Pipelines (SDK) e il pacchetto del codice.

    python pipeline/build_pipeline.py --env dev

Scrive in build/<env>/:
    training-pipeline.json   preprocess → train → evaluate → condizione RMSE → registrazione
    drift-pipeline.json      controllo giornaliero del drift sull'endpoint
    sourcedir.tar.gz         codice del training job (train.py + inference.py + src/ della sezione 02)
    manifest.json            elenco dei file che Terraform carica su S3 e prefisso di destinazione

Poi `terraform apply` carica il codice su S3 e crea/aggiorna le pipeline (`aws_sagemaker_pipeline`).

Perché così: lo script NON crea nulla su AWS. I nomi di bucket e ruoli seguono la stessa
convenzione di Terraform (vedi `names()` qui sotto e `locals` in terraform/main.tf), quindi la
definizione si può generare prima che le risorse esistano e tutto si crea con un solo `apply`.
Unica chiamata AWS: `sts get-caller-identity` per l'account id (oppure `--account-id`).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import tarfile
from pathlib import Path

import boto3
from sagemaker.inputs import TrainingInput
from sagemaker.model import Model
from sagemaker.model_metrics import MetricsSource, ModelMetrics
from sagemaker.processing import ProcessingInput, ProcessingOutput
from sagemaker.sklearn.estimator import SKLearn
from sagemaker.sklearn.processing import SKLearnProcessor
from sagemaker.workflow.condition_step import ConditionStep
from sagemaker.workflow.conditions import ConditionLessThanOrEqualTo
from sagemaker.workflow.execution_variables import ExecutionVariables
from sagemaker.workflow.fail_step import FailStep
from sagemaker.workflow.functions import Join, JsonGet
from sagemaker.workflow.model_step import ModelStep
from sagemaker.workflow.parameters import ParameterFloat, ParameterString
from sagemaker.workflow.pipeline import Pipeline
from sagemaker.workflow.pipeline_context import PipelineSession
from sagemaker.workflow.properties import PropertyFile
from sagemaker.workflow.steps import ProcessingStep, TrainingStep

PROJECT_DIR = Path(__file__).resolve().parents[1]          # 03-production/p1-nyc-taxi-tip
REPO_DIR = PROJECT_DIR.parents[1]                          # linear-regression
SECTION02_SRC = REPO_DIR / "02-sklearn" / "p1-nyc-taxi-tip" / "src"
SRC = PROJECT_DIR / "src"
STEPS = PROJECT_DIR / "pipeline" / "steps"

# File del training job (sourcedir.tar.gz): nome nel pacchetto → file locale
SOURCEDIR_FILES = {
    "train.py": SRC / "train.py",
    "inference.py": SRC / "inference.py",
    "schema.py": SRC / "schema.py",
    "monitoring.py": SRC / "monitoring.py",
    "requirements.txt": SRC / "requirements.txt",
    "src/__init__.py": SECTION02_SRC / "__init__.py",
    "src/pipeline.py": SECTION02_SRC / "pipeline.py",
    "src/data.py": SECTION02_SRC / "data.py",
}
# File caricati "sciolti" su S3 (script degli step di processing + libreria della sezione 02)
LOOSE_FILES = {
    "steps/preprocess.py": STEPS / "preprocess.py",
    "steps/evaluate.py": STEPS / "evaluate.py",
    "steps/drift.py": STEPS / "drift.py",
    "lib/src/__init__.py": SECTION02_SRC / "__init__.py",
    "lib/src/pipeline.py": SECTION02_SRC / "pipeline.py",
    "lib/src/data.py": SECTION02_SRC / "data.py",
}


def names(cfg: dict, account_id: str) -> dict:
    """Convenzione dei nomi: DEVE coincidere con `locals` in terraform/main.tf."""
    name = f"{cfg['project']}-{cfg['problem']}-{cfg['env']}"
    return {
        "name": name,
        "raw_bucket": f"{name}-raw-{account_id}",
        "processed_bucket": f"{name}-processed-{account_id}",
        "artifacts_bucket": f"{name}-artifacts-{account_id}",
        "pipeline_role": f"arn:aws:iam::{account_id}:role/{name}-pipeline",
        "monitoring_role": f"arn:aws:iam::{account_id}:role/{name}-monitoring",
        "model_package_group": name,
        "endpoint": name,
        "metric_namespace": f"{cfg['project']}/{cfg['problem']}",
        # Copia dell'immagine sklearn di AWS nel nostro ECR (terraform/inference_image.tf):
        # gli endpoint serverless non possono scaricare dal repository di AWS.
        "inference_repo": f"{account_id}.dkr.ecr.{cfg['region']}.amazonaws.com/{name}-sklearn",
    }


def make_sourcedir(path: Path) -> None:
    """tar.gz deterministico (date e proprietari azzerati): stesso codice → stesso hash → nessun diff in Terraform."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for arcname, src in sorted(SOURCEDIR_FILES.items()):
            data = src.read_bytes()
            info = tarfile.TarInfo(arcname)
            info.size, info.mode, info.mtime = len(data), 0o644, 0
            tar.addfile(info, io.BytesIO(data))
    with gzip.GzipFile(path, mode="wb", mtime=0) as gz:
        gz.write(buf.getvalue())


def code_hash(files: dict[str, Path]) -> str:
    h = hashlib.sha256()
    for key, path in sorted(files.items()):
        h.update(key.encode())
        h.update(path.read_bytes())
    return h.hexdigest()[:12]


def training_pipeline(cfg: dict, n: dict, code_uri: str, session: PipelineSession) -> Pipeline:
    fw = cfg["sklearn_framework_version"]
    # Inferenza: la stessa immagine di AWS, copiata nel nostro ECR (make mirror-image)
    inference_image = f"{n['inference_repo']}:{fw}-cpu-py3"
    exec_id = ExecutionVariables.PIPELINE_EXECUTION_ID

    # --- Parametri modificabili a ogni esecuzione (scripts/run_pipeline.py) ---
    instance_type = ParameterString("InstanceType", default_value=cfg["pipeline_instance_type"])
    approval = ParameterString("ModelApprovalStatus", default_value="PendingManualApproval")
    rmse_threshold = ParameterFloat("RmseThreshold", default_value=float(cfg["rmse_threshold"]))

    def processor(job: str) -> SKLearnProcessor:
        return SKLearnProcessor(
            framework_version=fw, role=n["pipeline_role"], instance_type=instance_type,
            instance_count=1, base_job_name=f"{n['name']}-{job}", sagemaker_session=session,
        )

    # 1. Preprocessing: download da Hugging Face → Parquet train/validation/test
    def out(bucket: str, *parts) -> Join:
        return Join(on="/", values=[f"s3://{bucket}/nyc-taxi", exec_id, *parts])

    step_prep = ProcessingStep(
        name="Preprocess",
        step_args=processor("preprocess").run(
            code=f"{code_uri}/steps/preprocess.py",
            inputs=[ProcessingInput(source=f"{code_uri}/lib", destination="/opt/ml/processing/input/lib", input_name="lib")],
            outputs=[
                ProcessingOutput(output_name="raw", source="/opt/ml/processing/raw", destination=out(n["raw_bucket"])),
                *[
                    ProcessingOutput(output_name=s, source=f"/opt/ml/processing/{s}", destination=out(n["processed_bucket"], s))
                    for s in ("train", "validation", "test")
                ],
            ],
        ),
    )

    # 2. Training: train.py nel container sklearn (script mode)
    estimator = SKLearn(
        entry_point="train.py",
        source_dir=f"{code_uri}/sourcedir.tar.gz",  # già su S3 (caricato da Terraform): l'SDK non carica nulla
        framework_version=fw,
        py_version="py3",
        role=n["pipeline_role"],
        instance_type=instance_type,
        instance_count=1,
        base_job_name=f"{n['name']}-train",
        output_path=f"s3://{n['artifacts_bucket']}/training",
        code_location=f"s3://{n['artifacts_bucket']}/training",
        hyperparameters={"regressor": "linear", "log-target": 0},  # scelta di 02_modeling (metrics.json)
        metric_definitions=[
            {"Name": f"validation:{m}", "Regex": f"validation:{m}=(-?[0-9.]+);"} for m in ("rmse", "mae", "r2")
        ],
        disable_profiler=True,
        debugger_hook_config=False,
        sagemaker_session=session,
    )
    outputs = step_prep.properties.ProcessingOutputConfig.Outputs
    step_train = TrainingStep(
        name="Train",
        step_args=estimator.fit({
            "train": TrainingInput(outputs["train"].S3Output.S3Uri),
            "validation": TrainingInput(outputs["validation"].S3Output.S3Uri),
        }),
    )
    model_data = step_train.properties.ModelArtifacts.S3ModelArtifacts

    # 3. Valutazione sul test set
    evaluation = PropertyFile(name="Evaluation", output_name="evaluation", path="evaluation.json")
    step_eval = ProcessingStep(
        name="Evaluate",
        step_args=processor("evaluate").run(
            code=f"{code_uri}/steps/evaluate.py",
            inputs=[
                ProcessingInput(source=model_data, destination="/opt/ml/processing/model", input_name="model"),
                ProcessingInput(source=outputs["test"].S3Output.S3Uri, destination="/opt/ml/processing/test", input_name="test"),
            ],
            outputs=[
                ProcessingOutput(
                    output_name="evaluation", source="/opt/ml/processing/evaluation",
                    destination=Join(on="/", values=[f"s3://{n['artifacts_bucket']}/evaluation", exec_id]),
                ),
            ],
        ),
        property_files=[evaluation],
    )

    # 4. Registrazione nel Model Registry. L'artefatto contiene già il codice di inferenza
    #    (code/inference.py), quindi basta dire al container dove trovarlo.
    model = Model(
        image_uri=inference_image,
        model_data=model_data,
        role=n["pipeline_role"],
        env={
            "SAGEMAKER_PROGRAM": "inference.py",
            "SAGEMAKER_SUBMIT_DIRECTORY": "/opt/ml/model/code",
            # Serverless gira come utente non root: senza questo `import inference` fallisce
            "PYTHONPATH": "/opt/ml/model/code",
        },
        sagemaker_session=session,
    )
    eval_uri = step_eval.properties.ProcessingOutputConfig.Outputs["evaluation"].S3Output.S3Uri
    step_register = ModelStep(
        name="Register",
        step_args=model.register(
            content_types=["application/json"],
            response_types=["application/json"],
            inference_instances=["ml.t2.medium", "ml.m5.large", "ml.c5.large", "ml.c5.xlarge"],
            transform_instances=["ml.m5.large"],
            model_package_group_name=n["model_package_group"],
            approval_status=approval,
            model_metrics=ModelMetrics(
                model_statistics=MetricsSource(
                    s3_uri=Join(on="/", values=[eval_uri, "evaluation.json"]), content_type="application/json"
                )
            ),
            description="Mancia suggerita NYC taxi - regressione lineare (sezione 02)",
        ),
    )

    # 5. Si registra solo se l'RMSE sul test è sotto la soglia
    rmse = JsonGet(step_name=step_eval.name, property_file=evaluation, json_path="regression_metrics.rmse.value")
    step_check = ConditionStep(
        name="CheckRmse",
        conditions=[ConditionLessThanOrEqualTo(left=rmse, right=rmse_threshold)],
        if_steps=[step_register],
        else_steps=[FailStep(name="RmseTooHigh", error_message=Join(on=" ", values=["RMSE sul test sopra la soglia", rmse_threshold]))],
    )

    return Pipeline(
        name=f"{n['name']}-training",
        parameters=[instance_type, approval, rmse_threshold],
        steps=[step_prep, step_train, step_eval, step_check],
        sagemaker_session=session,
    )


def drift_pipeline(cfg: dict, n: dict, code_uri: str, session: PipelineSession) -> Pipeline:
    processor = SKLearnProcessor(
        framework_version=cfg["sklearn_framework_version"], role=n["monitoring_role"],
        instance_type="ml.m5.large", instance_count=1, base_job_name=f"{n['name']}-drift",
        sagemaker_session=session,
    )
    step = ProcessingStep(
        name="DriftCheck",
        step_args=processor.run(
            code=f"{code_uri}/steps/drift.py",
            arguments=[
                "--endpoint-name", n["endpoint"],
                "--capture-uri", f"s3://{n['artifacts_bucket']}/data-capture",
                "--report-uri", f"s3://{n['artifacts_bucket']}/monitoring/drift",
                "--metric-namespace", n["metric_namespace"],
                "--lookback-hours", "24",
                "--psi-threshold", "0.2",
            ],
        ),
    )
    return Pipeline(name=f"{n['name']}-drift", steps=[step], sagemaker_session=session)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env", required=True, choices=["dev", "prod"])
    parser.add_argument("--account-id", help="default: account delle credenziali AWS correnti")
    args = parser.parse_args()

    cfg = json.loads((PROJECT_DIR / "terraform" / "envs" / f"{args.env}.tfvars.json").read_text())
    boto_session = boto3.Session(region_name=cfg["region"])
    account_id = args.account_id or boto_session.client("sts").get_caller_identity()["Account"]
    n = names(cfg, account_id)

    out_dir = PROJECT_DIR / "build" / args.env
    out_dir.mkdir(parents=True, exist_ok=True)
    make_sourcedir(out_dir / "sourcedir.tar.gz")

    files = {"sourcedir.tar.gz": out_dir / "sourcedir.tar.gz", **LOOSE_FILES}
    code_prefix = f"code/{code_hash(files)}"
    code_uri = f"s3://{n['artifacts_bucket']}/{code_prefix}"

    session = PipelineSession(boto_session=boto_session)
    definitions = {
        "training-pipeline.json": training_pipeline(cfg, n, code_uri, session),
        "drift-pipeline.json": drift_pipeline(cfg, n, code_uri, session),
    }
    for filename, pipeline in definitions.items():
        definition = json.dumps(json.loads(pipeline.definition()), indent=2, sort_keys=True)
        (out_dir / filename).write_text(definition + "\n")

    manifest = {
        "code_prefix": code_prefix,
        # percorsi relativi alla cartella del progetto (03-production/p1-nyc-taxi-tip)
        "files": {key: os.path.relpath(path, PROJECT_DIR) for key, path in files.items()},
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"definizioni e codice in {out_dir.relative_to(PROJECT_DIR)}/ (codice → {code_uri})")


if __name__ == "__main__":
    main()
