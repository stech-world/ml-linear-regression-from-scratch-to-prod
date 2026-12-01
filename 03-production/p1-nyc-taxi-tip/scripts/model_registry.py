"""Gestione del Model Registry e scelta del modello da servire.

    python scripts/model_registry.py list    --env prod              # versioni, stato, RMSE, quale è in servizio
    python scripts/model_registry.py approve --env prod 3            # approvazione manuale
    python scripts/model_registry.py approve --env prod 3 --reject
    python scripts/model_registry.py deploy  --env prod 3            # scrive l'ARN nei tfvars (poi: make apply)
    python scripts/model_registry.py purge   --env dev --yes         # cancella tutte le versioni (prima del destroy)

Rollback = `deploy` della versione precedente + `make apply`.
"""

from __future__ import annotations

import argparse
import json
import sys
from urllib.parse import urlparse

from common import load_config, session, tfvars_path


def packages(sm, group: str) -> list[dict]:
    paginator = sm.get_paginator("list_model_packages")
    result = []
    for page in paginator.paginate(ModelPackageGroupName=group, SortBy="CreationTime", SortOrder="Descending"):
        result += page["ModelPackageSummaryList"]
    return result


def find(sm, group: str, version: int) -> dict:
    for pkg in packages(sm, group):
        if pkg["ModelPackageVersion"] == version:
            return pkg
    sys.exit(f"versione {version} non trovata nel gruppo {group}")


def test_rmse(sm, s3, arn: str) -> str:
    try:
        uri = sm.describe_model_package(ModelPackageName=arn)["ModelMetrics"]["ModelQuality"]["Statistics"]["S3Uri"]
        u = urlparse(uri)
        report = json.loads(s3.get_object(Bucket=u.netloc, Key=u.path.lstrip("/"))["Body"].read())
        return f"{report['regression_metrics']['rmse']['value']:.4f}"
    except Exception:  # metriche non disponibili: non blocca l'elenco
        return "-"


def cmd_list(cfg, sm, s3, args) -> None:
    deployed = cfg.get("model_package_arn")
    print(f"{'ver':>4}  {'stato':<22} {'creato':<17} {'RMSE test':>9}")
    for pkg in packages(sm, cfg["name"]):
        mark = "  ← in servizio" if pkg["ModelPackageArn"] == deployed else ""
        print(f"{pkg['ModelPackageVersion']:>4}  {pkg['ModelApprovalStatus']:<22} "
              f"{pkg['CreationTime']:%Y-%m-%d %H:%M} {test_rmse(sm, s3, pkg['ModelPackageArn']):>9}{mark}")


def cmd_approve(cfg, sm, s3, args) -> None:
    pkg = find(sm, cfg["name"], args.version)
    status = "Rejected" if args.reject else "Approved"
    sm.update_model_package(
        ModelPackageArn=pkg["ModelPackageArn"],
        ModelApprovalStatus=status,
        ApprovalDescription=args.note or f"{status} da scripts/model_registry.py",
    )
    print(f"versione {args.version}: {status}")


def cmd_deploy(cfg, sm, s3, args) -> None:
    pkg = find(sm, cfg["name"], args.version)
    if pkg["ModelApprovalStatus"] != "Approved":
        sys.exit(f"la versione {args.version} è {pkg['ModelApprovalStatus']}: approvarla prima del deploy")

    path = tfvars_path(cfg["env"])
    tfvars = json.loads(path.read_text())
    previous = tfvars.get("model_package_arn")
    tfvars["model_package_arn"] = pkg["ModelPackageArn"]
    path.write_text(json.dumps(tfvars, indent=2) + "\n")

    print(f"{path.name}: model_package_arn → versione {args.version}")
    if previous:
        print(f"(versione precedente, per un eventuale rollback: {previous.rsplit('/', 1)[-1]})")
    print(f"ora: make apply ENV={cfg['env']}")


def cmd_purge(cfg, sm, s3, args) -> None:
    pkgs = packages(sm, cfg["name"])
    if not args.yes:
        sys.exit(f"cancellerebbe {len(pkgs)} versioni da {cfg['name']}: rilanciare con --yes")
    for pkg in pkgs:
        sm.delete_model_package(ModelPackageName=pkg["ModelPackageArn"])
        print("cancellata versione", pkg["ModelPackageVersion"])


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("list", "approve", "deploy", "purge"):
        p = sub.add_parser(name)
        p.add_argument("--env", required=True, choices=["dev", "prod"])
        if name in ("approve", "deploy"):
            p.add_argument("version", type=int)
        if name == "approve":
            p.add_argument("--reject", action="store_true")
            p.add_argument("--note")
        if name == "purge":
            p.add_argument("--yes", action="store_true")
    args = parser.parse_args()

    cfg = load_config(args.env)
    aws = session(cfg)
    commands = {"list": cmd_list, "approve": cmd_approve, "deploy": cmd_deploy, "purge": cmd_purge}
    commands[args.command](cfg, aws.client("sagemaker"), aws.client("s3"), args)


if __name__ == "__main__":
    main()
