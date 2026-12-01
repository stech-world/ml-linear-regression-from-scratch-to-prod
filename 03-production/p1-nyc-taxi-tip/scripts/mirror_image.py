"""Copia l'immagine prebuilt scikit-learn di AWS nel repository ECR del progetto.

    python scripts/mirror_image.py --env dev        (con il Makefile: make mirror-image ENV=dev)

Serve Docker avviato (Docker Desktop). Va rifatto solo quando cambia
`sklearn_framework_version` nei tfvars. Rilanciarlo è innocuo: ricarica la stessa immagine.

Perché: gli endpoint serverless scaricano l'immagine con l'identità del servizio SageMaker,
che il repository di AWS non autorizza; il nostro repository sì (terraform/inference_image.tf).
"""

from __future__ import annotations

import argparse
import base64
import subprocess
import sys

from common import load_config, session
from sagemaker import image_uris


def run(*cmd: str, stdin: str | None = None) -> None:
    print("$", " ".join(cmd))
    subprocess.run(cmd, input=stdin, text=True, check=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", required=True, choices=["dev", "prod"])
    args = parser.parse_args()

    cfg = load_config(args.env)
    aws = session(cfg)
    account = aws.client("sts").get_caller_identity()["Account"]
    fw = cfg["sklearn_framework_version"]

    source = image_uris.retrieve("sklearn", cfg["region"], version=fw, py_version="py3", instance_type="ml.m5.large")
    target = f"{account}.dkr.ecr.{cfg['region']}.amazonaws.com/{cfg['name']}-sklearn:{fw}-cpu-py3"

    # Un token ECR vale per tutti i registry della regione a cui le tue credenziali hanno accesso
    token = aws.client("ecr").get_authorization_token()["authorizationData"][0]["authorizationToken"]
    password = base64.b64decode(token).decode().split(":", 1)[1]
    for registry in {source.split("/")[0], target.split("/")[0]}:
        run("docker", "login", "--username", "AWS", "--password-stdin", registry, stdin=password)

    try:
        # I container SageMaker sono x86_64: su un Mac Apple Silicon va chiesta esplicitamente
        run("docker", "pull", "--platform", "linux/amd64", source)
        run("docker", "tag", source, target)
        run("docker", "push", target)
    except subprocess.CalledProcessError:
        sys.exit("copia fallita: Docker è avviato? Il repository esiste (make apply)?")

    print(f"\nimmagine pronta: {target}")


if __name__ == "__main__":
    main()
