# Ruolo IAM assunto da SageMaker (job, pipeline, endpoint).
#
# Contiene solo i permessi che servono a QUALSIASI componente SageMaker:
#   - scaricare le immagini Docker prebuilt da ECR
#   - scrivere i log in CloudWatch Logs e le metriche in CloudWatch
# I permessi specifici del componente (quali bucket, quali API) arrivano da `policy_json`.

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.0"
    }
  }
}

variable "name" {
  type = string
}

variable "policy_json" {
  description = "Policy IAM (JSON) con i permessi specifici del componente."
  type        = string
}

variable "can_pass_itself" {
  description = "True per pipeline/job che avviano altri job SageMaker con lo stesso ruolo."
  type        = bool
  default     = false
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  role_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.name}"
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["sagemaker.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "this" {
  name               = var.name
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

data "aws_iam_policy_document" "common" {
  statement {
    sid       = "PullPrebuiltImages"
    actions   = ["ecr:GetAuthorizationToken", "ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage"]
    resources = ["*"]
  }

  statement {
    sid = "WriteLogs"
    actions = [
      "logs:CreateLogGroup",
      "logs:CreateLogStream",
      "logs:PutLogEvents",
      "logs:DescribeLogStreams",
    ]
    resources = ["arn:aws:logs:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/sagemaker/*"]
  }

  statement {
    sid       = "WriteMetrics"
    actions   = ["cloudwatch:PutMetricData"]
    resources = ["*"] # PutMetricData non supporta ARN di risorsa
  }

  dynamic "statement" {
    for_each = var.can_pass_itself ? [1] : []
    content {
      sid       = "PassOwnRoleToSageMaker"
      actions   = ["iam:PassRole"]
      resources = [local.role_arn]
      condition {
        test     = "StringEquals"
        variable = "iam:PassedToService"
        values   = ["sagemaker.amazonaws.com"]
      }
    }
  }
}

resource "aws_iam_role_policy" "common" {
  name   = "common"
  role   = aws_iam_role.this.id
  policy = data.aws_iam_policy_document.common.json
}

resource "aws_iam_role_policy" "specific" {
  name   = "specific"
  role   = aws_iam_role.this.id
  policy = var.policy_json
}

output "arn" {
  value = aws_iam_role.this.arn
}

output "name" {
  value = aws_iam_role.this.name
}
