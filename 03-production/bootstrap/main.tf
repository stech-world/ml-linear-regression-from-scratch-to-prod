# Bootstrap: le uniche risorse condivise da p1 e p2, da creare UNA volta per account.
#
#   1. AWS Budget con allarme email (prima di tutto il resto, così ogni costo è sotto controllo)
#   2. Bucket S3 per lo state remoto di Terraform di tutti i problemi/ambienti
#
# Lo state di questo modulo resta LOCALE (terraform.tfstate in questa cartella):
# non può stare nel bucket che lui stesso crea. Non cancellarlo.
#
#   terraform init
#   terraform apply -var="alert_email=tu@example.com" -var="owner=nome"

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "region" {
  type    = string
  default = "eu-west-1"
}

variable "project" {
  type    = string
  default = "linreg"
}

variable "owner" {
  description = "Chi è responsabile delle risorse (tag obbligatorio)."
  type        = string
}

variable "alert_email" {
  description = "Email che riceve gli avvisi di budget."
  type        = string
}

variable "monthly_budget_usd" {
  description = "Soglia mensile del budget. AWS Budgets lavora in USD (20 USD ≈ 18-19 €)."
  type        = number
  default     = 20
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      project = var.project
      problem = "shared"
      env     = "shared"
      owner   = var.owner
    }
  }
}

data "aws_caller_identity" "current" {}

resource "aws_budgets_budget" "monthly" {
  name         = "${var.project}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  # Avviso quando la spesa REALE supera l'80% ...
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.alert_email]
  }

  # ... e quando la PREVISIONE di fine mese supera il 100%.
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alert_email]
  }
}

module "tfstate_bucket" {
  source = "../modules/s3-bucket"
  name   = "${var.project}-tfstate-${data.aws_caller_identity.current.account_id}"
  # Mai force_destroy: lo state è l'unica "memoria" di cosa Terraform ha creato.
  force_destroy           = false
  noncurrent_version_days = 90
}

output "tfstate_bucket" {
  description = "Da copiare in p1-nyc-taxi-tip/terraform/envs/*.backend.hcl"
  value       = module.tfstate_bucket.name
}
