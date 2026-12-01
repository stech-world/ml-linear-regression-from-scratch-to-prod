# Allarmi CloudWatch → SNS (email). Ricevono anche la notifica di rientro (OK).
#
# SLO: latenza p95 < 200 ms lato API, error rate < 1%.
# Con l'endpoint serverless gli avvii a freddo durano secondi: in dev la soglia di
# latenza è più alta, altrimenti l'allarme suonerebbe a ogni avvio.

locals {
  api_latency_p95_ms = local.serverless ? 5000 : 200
  alarm_actions      = [var.alarm_topic_arn]
  endpoint_dimensions = {
    EndpointName = aws_sagemaker_endpoint.this.name
    VariantName  = local.variant
  }
}

resource "aws_cloudwatch_metric_alarm" "api_latency_p95" {
  alarm_name          = "${var.name}-api-latency-p95"
  alarm_description   = "Latenza p95 dell'API sopra ${local.api_latency_p95_ms} ms (SLO)"
  namespace           = "AWS/ApiGateway"
  metric_name         = "Latency"
  dimensions          = { ApiName = aws_api_gateway_rest_api.this.name }
  extended_statistic  = "p95"
  period              = 60
  evaluation_periods  = 5
  datapoints_to_alarm = 3 # 3 minuti su 5: ignora un singolo picco
  threshold           = local.api_latency_p95_ms
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  ok_actions          = local.alarm_actions
}

resource "aws_cloudwatch_metric_alarm" "api_5xx_rate" {
  alarm_name          = "${var.name}-api-5xx-rate"
  alarm_description   = "Più dell'1% delle richieste all'API termina con 5xx (SLO)"
  namespace           = "AWS/ApiGateway"
  metric_name         = "5XXError"
  dimensions          = { ApiName = aws_api_gateway_rest_api.this.name }
  statistic           = "Average" # 5XXError vale 0/1 per richiesta: la media è il tasso di errore
  period              = 300
  evaluation_periods  = 1
  threshold           = 0.01
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  ok_actions          = local.alarm_actions
}

resource "aws_cloudwatch_metric_alarm" "endpoint_5xx" {
  alarm_name          = "${var.name}-endpoint-5xx"
  alarm_description   = "L'endpoint SageMaker ha restituito errori 5xx"
  namespace           = "AWS/SageMaker"
  metric_name         = "Invocation5XXErrors"
  dimensions          = local.endpoint_dimensions
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  ok_actions          = local.alarm_actions
}

resource "aws_cloudwatch_metric_alarm" "endpoint_latency_p95" {
  alarm_name          = "${var.name}-endpoint-model-latency-p95"
  alarm_description   = "Tempo di calcolo del modello (p95) sopra 100 ms"
  namespace           = "AWS/SageMaker"
  metric_name         = "ModelLatency" # in microsecondi
  dimensions          = local.endpoint_dimensions
  extended_statistic  = "p95"
  period              = 60
  evaluation_periods  = 5
  datapoints_to_alarm = 3
  threshold           = 100000
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = local.alarm_actions
  ok_actions          = local.alarm_actions
}
