# Un solo topic SNS per tutte le notifiche dell'ambiente (allarmi CloudWatch + eventi).

module "alerts" {
  source = "../../modules/sns-alerts"
  name   = "${local.name}-alerts"
  email  = var.alert_email
}

# Esecuzione fallita di una qualsiasi pipeline dell'ambiente (training o drift)
resource "aws_cloudwatch_event_rule" "pipeline_failed" {
  name        = "${local.name}-pipeline-failed"
  description = "SageMaker Pipeline fallita"
  event_pattern = jsonencode({
    source        = ["aws.sagemaker"]
    "detail-type" = ["SageMaker Model Building Pipeline Execution Status Change"]
    detail = {
      currentPipelineExecutionStatus = ["Failed"]
      pipelineArn                    = [{ prefix = "arn:aws:sagemaker:${var.region}:${local.account_id}:pipeline/${local.name}" }]
    }
  })
}

resource "aws_cloudwatch_event_target" "pipeline_failed" {
  rule = aws_cloudwatch_event_rule.pipeline_failed.name
  arn  = module.alerts.topic_arn
}

# Nuova versione registrata in attesa di approvazione manuale
resource "aws_cloudwatch_event_rule" "model_pending_approval" {
  name        = "${local.name}-model-pending-approval"
  description = "Nuovo modello nel Model Registry da approvare"
  event_pattern = jsonencode({
    source        = ["aws.sagemaker"]
    "detail-type" = ["SageMaker Model Package State Change"]
    detail = {
      ModelPackageGroupName = [local.name]
      ModelApprovalStatus   = ["PendingManualApproval"]
    }
  })
}

resource "aws_cloudwatch_event_target" "model_pending_approval" {
  rule = aws_cloudwatch_event_rule.model_pending_approval.name
  arn  = module.alerts.topic_arn
}
