"""Utility condivise dagli script: configurazione dell'ambiente e client AWS."""

from __future__ import annotations

import json
from pathlib import Path

import boto3

PROJECT = Path(__file__).resolve().parents[1]


def tfvars_path(env: str) -> Path:
    return PROJECT / "terraform" / "envs" / f"{env}.tfvars.json"


def load_config(env: str) -> dict:
    cfg = json.loads(tfvars_path(env).read_text())
    cfg["name"] = f"{cfg['project']}-{cfg['problem']}-{cfg['env']}"  # = locals.name in Terraform
    return cfg


def session(cfg: dict) -> boto3.Session:
    return boto3.Session(region_name=cfg["region"])
