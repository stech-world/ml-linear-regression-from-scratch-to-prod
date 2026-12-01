# Controllo giornaliero di data quality / drift (solo endpoint a istanze, che hanno il data capture).
#
#   EventBridge Scheduler (ogni giorno) → SageMaker Pipeline "drift" → Processing job (drift.py)
#     → report su s3://<artifacts>/monitoring/drift/date=AAAA-MM-GG/report.json
#     → metriche CloudWatch <metric_namespace>: RecordsAnalyzed, DriftedFeatures, MaxPSI
#     → allarme se DriftedFeatures > 0
#
# Perché non SageMaker Model Monitor: AWS non lo apre più ai nuovi clienti
# (e comunque non supporta gli endpoint serverless). Questa è la sostituzione consigliata da AWS:
# job di analisi propri + metriche e allarmi CloudWatch.

locals {
  drift_count = local.data_capture ? 1 : 0
}

# --- Ruolo del job di drift ---
data "aws_iam_policy_document" "monitoring" {
  count = local.drift_count

  statement {
    sid       = "ListArtifacts"
    actions   = ["s3:ListBucket"]
    resources = [var.artifacts_bucket_arn]
  }
  statement {
    sid     = "ReadCaptureModelsAndCode"
    actions = ["s3:GetObject"]
    resources = [
      "${var.artifacts_bucket_arn}/data-capture/*",
      "${var.artifacts_bucket_arn}/training/*",
      "${var.artifacts_bucket_arn}/code/*",
    ]
  }
  statement {
    sid       = "WriteReports"
    actions   = ["s3:PutObject"]
    resources = ["${var.artifacts_bucket_arn}/monitoring/*"]
  }
  statement {
    sid = "FindDeployedModel"
    actions = [
      "sagemaker:DescribeEndpoint",
      "sagemaker:DescribeEndpointConfig",
      "sagemaker:DescribeModel",
      "sagemaker:DescribeModelPackage",
    ]
    resources = [
      "arn:aws:sagemaker:${var.region}:${var.account_id}:endpoint/${var.name}",
      "arn:aws:sagemaker:${var.region}:${var.account_id}:endpoint-config/${var.name}-*",
      "arn:aws:sagemaker:${var.region}:${var.account_id}:model/${var.name}-*",
      "arn:aws:sagemaker:${var.region}:${var.account_id}:model-package/${var.name}/*",
    ]
  }
  statement {
    sid = "RunProcessingJob"
    actions = [
      "sagemaker:CreateProcessingJob",
      "sagemaker:DescribeProcessingJob",
      "sagemaker:StopProcessingJob",
      "sagemaker:AddTags",
      "sagemaker:ListTags",
    ]
    resources = ["arn:aws:sagemaker:${var.region}:${var.account_id}:processing-job/*"]
  }
}

module "monitoring_role" {
  count  = local.drift_count
  source = "../../../modules/sagemaker-role"

  name            = "${var.name}-monitoring" # = names()["monitoring_role"] in build_pipeline.py
  policy_json     = data.aws_iam_policy_document.monitoring[0].json
  can_pass_itself = true
}

resource "aws_sagemaker_pipeline" "drift" {
  count = local.drift_count

  pipeline_name         = "${var.name}-drift"
  pipeline_display_name = "${var.name}-drift"
  pipeline_description  = "Controllo giornaliero del drift sulle richieste dell'endpoint"
  role_arn              = module.monitoring_role[0].arn
  pipeline_definition   = var.drift_pipeline_definition
}

# --- Schedule giornaliero ---
data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [var.account_id]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  count              = local.drift_count
  name               = "${var.name}-drift-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

resource "aws_iam_role_policy" "scheduler" {
  count = local.drift_count
  name  = "start-drift-pipeline"
  role  = aws_iam_role.scheduler[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "sagemaker:StartPipelineExecution"
      Resource = aws_sagemaker_pipeline.drift[0].arn
    }]
  })
}

resource "aws_scheduler_schedule" "drift" {
  count = local.drift_count

  name                         = "${var.name}-drift-daily"
  schedule_expression          = var.drift_schedule
  schedule_expression_timezone = "Europe/Rome"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_sagemaker_pipeline.drift[0].arn
    role_arn = aws_iam_role.scheduler[0].arn
  }
}

resource "aws_cloudwatch_metric_alarm" "drift" {
  count = local.drift_count

  alarm_name          = "${var.name}-data-drift"
  alarm_description   = "Almeno una feature ha PSI > 0.2 rispetto al training: vedere il report in s3://${var.artifacts_bucket_name}/monitoring/drift/"
  namespace           = var.metric_namespace
  metric_name         = "DriftedFeatures"
  dimensions          = { EndpointName = aws_sagemaker_endpoint.this.name }
  statistic           = "Maximum"
  period              = 86400
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alarm_topic_arn]
  ok_actions          = [var.alarm_topic_arn]
}
