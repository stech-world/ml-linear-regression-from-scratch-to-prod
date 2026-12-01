# P1 – Mancia taxi NYC: infrastruttura completa di un ambiente (dev o prod).
#
#   storage.tf    bucket raw / processed / artifacts
#   alerts.tf     SNS + notifiche EventBridge (pipeline fallita, modello da approvare)
#   training.tf   ruolo della pipeline, Model Registry, codice su S3, SageMaker Pipeline
#   serving/      endpoint, auto scaling, Lambda, API Gateway, allarmi, drift (solo se c'è un modello)
#
# Uso (vedi Makefile):  make apply ENV=dev

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
  }
  # Configurazione in envs/<env>.backend.hcl (uno state separato per ambiente)
  backend "s3" {}
}

provider "aws" {
  region = var.region
  # Tag obbligatori applicati automaticamente a tutte le risorse
  default_tags {
    tags = local.tags
  }
}

data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  # Convenzione dei nomi: DEVE coincidere con names() in pipeline/build_pipeline.py
  name = "${var.project}-${var.problem}-${var.env}"

  tags = {
    project = var.project
    problem = var.problem
    env     = var.env
    owner   = var.owner
  }

  build_dir = "${path.module}/../build/${var.env}"
}
