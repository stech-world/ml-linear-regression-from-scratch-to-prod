"""Avvia la pipeline di training e ne segue l'avanzamento.

    python scripts/run_pipeline.py --env dev            # avvia e attende la fine (~15-20 min)
    python scripts/run_pipeline.py --env dev --no-wait

In dev il modello registrato è già "Approved" (auto_approve_models = true nei tfvars);
in prod resta "PendingManualApproval" e arriva una mail di richiesta approvazione.
"""

from __future__ import annotations

import argparse
import time
from datetime import datetime

from common import load_config, session


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", required=True, choices=["dev", "prod"])
    parser.add_argument("--no-wait", action="store_true")
    parser.add_argument("--rmse-threshold", type=float, help="sovrascrive il default della pipeline")
    args = parser.parse_args()

    cfg = load_config(args.env)
    sm = session(cfg).client("sagemaker")

    params = [{
        "Name": "ModelApprovalStatus",
        "Value": "Approved" if cfg["auto_approve_models"] else "PendingManualApproval",
    }]
    if args.rmse_threshold is not None:
        params.append({"Name": "RmseThreshold", "Value": str(args.rmse_threshold)})

    execution_arn = sm.start_pipeline_execution(
        PipelineName=f"{cfg['name']}-training",
        PipelineExecutionDisplayName=f"run-{datetime.now():%Y%m%d-%H%M%S}",
        PipelineParameters=params,
    )["PipelineExecutionArn"]
    print("esecuzione avviata:", execution_arn)
    print("dove guardarla: SageMaker Studio → Pipelines (oppure i job in console: Training jobs / Processing jobs)")
    if args.no_wait:
        return

    seen: dict[str, str] = {}
    while True:
        steps = sm.list_pipeline_execution_steps(PipelineExecutionArn=execution_arn, SortOrder="Ascending")
        for step in steps["PipelineExecutionSteps"]:
            name, status = step["StepName"], step["StepStatus"]
            if seen.get(name) != status:
                seen[name] = status
                reason = f" — {step['FailureReason']}" if step.get("FailureReason") else ""
                print(f"{datetime.now():%H:%M:%S}  {name:<24} {status}{reason}")

        status = sm.describe_pipeline_execution(PipelineExecutionArn=execution_arn)["PipelineExecutionStatus"]
        if status in {"Succeeded", "Failed", "Stopped"}:
            break
        time.sleep(30)

    print("\nrisultato:", status)
    if status == "Succeeded":
        latest = sm.list_model_packages(
            ModelPackageGroupName=cfg["name"], SortBy="CreationTime", SortOrder="Descending", MaxResults=1
        )["ModelPackageSummaryList"][0]
        print(f"modello registrato: versione {latest['ModelPackageVersion']} ({latest['ModelApprovalStatus']})")
        print(f"prossimo passo:     make deploy-model ENV={args.env} VERSION={latest['ModelPackageVersion']}")


if __name__ == "__main__":
    main()
