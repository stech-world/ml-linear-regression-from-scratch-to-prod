# API pubblica per i tablet:  POST <api_url>  con header x-api-key
#
#   API Gateway (REST, API key + usage plan) → Lambda (validazione) → SageMaker InvokeEndpoint

locals {
  # Serverless: dopo qualche minuto senza richieste l'endpoint si spegne e il primo avvio
  # (cold start) dura ~30 s, al limite dei 29 s di API Gateway. Un solo tentativo lungo: se scade,
  # la Lambda risponde 503 "modello in avvio" prima del proprio timeout (invece di un 502 generico).
  # Istanze: sempre accese, risposte in millisecondi → 2 tentativi brevi.
  invoke_timeout_s    = local.serverless ? 25 : 2
  invoke_max_attempts = local.serverless ? 1 : 2
  lambda_timeout_s    = local.serverless ? 28 : 10
}

# --- Lambda ---
data "archive_file" "lambda" {
  type        = "zip"
  output_path = "${var.build_dir}/lambda.zip"

  source {
    content  = file("${var.lambda_source_dir}/lambda/handler.py")
    filename = "handler.py"
  }
  source {
    content  = file("${var.lambda_source_dir}/schema.py") # stessa validazione dell'endpoint
    filename = "schema.py"
  }
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "lambda" {
  statement {
    sid       = "InvokeEndpoint"
    actions   = ["sagemaker:InvokeEndpoint"]
    resources = [aws_sagemaker_endpoint.this.arn]
  }
  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.lambda.arn}:*"]
  }
}

resource "aws_iam_role" "lambda" {
  name               = "${var.name}-api-lambda"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy" "lambda" {
  name   = "invoke-endpoint"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda.json
}

resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${var.name}-api"
  retention_in_days = 30
}

resource "aws_lambda_function" "api" {
  function_name    = "${var.name}-api"
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256
  memory_size      = 256
  timeout          = local.lambda_timeout_s

  environment {
    variables = {
      ENDPOINT_NAME       = aws_sagemaker_endpoint.this.name
      INVOKE_TIMEOUT_S    = tostring(local.invoke_timeout_s)
      INVOKE_MAX_ATTEMPTS = tostring(local.invoke_max_attempts)
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda, aws_iam_role_policy.lambda]
}

# --- API Gateway REST ---
resource "aws_api_gateway_rest_api" "this" {
  name        = var.name
  description = "Mancia suggerita per le corse taxi"
  endpoint_configuration {
    types = ["REGIONAL"]
  }
}

resource "aws_api_gateway_resource" "tip" {
  rest_api_id = aws_api_gateway_rest_api.this.id
  parent_id   = aws_api_gateway_rest_api.this.root_resource_id
  path_part   = "tip"
}

resource "aws_api_gateway_method" "post_tip" {
  rest_api_id      = aws_api_gateway_rest_api.this.id
  resource_id      = aws_api_gateway_resource.tip.id
  http_method      = "POST"
  authorization    = "NONE"
  api_key_required = true # senza x-api-key valida → 403
}

resource "aws_api_gateway_integration" "lambda" {
  rest_api_id             = aws_api_gateway_rest_api.this.id
  resource_id             = aws_api_gateway_resource.tip.id
  http_method             = aws_api_gateway_method.post_tip.http_method
  type                    = "AWS_PROXY" # la Lambda riceve tutta la richiesta e decide la risposta
  integration_http_method = "POST"
  uri                     = aws_lambda_function.api.invoke_arn
}

resource "aws_lambda_permission" "api_gateway" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.this.execution_arn}/*/POST/tip"
}

# Risposte di errore generate da API Gateway (chiave mancante, throttling...) in JSON come le altre
resource "aws_api_gateway_gateway_response" "default_4xx" {
  rest_api_id   = aws_api_gateway_rest_api.this.id
  response_type = "DEFAULT_4XX"
  response_templates = {
    "application/json" = "{\"error\": \"$context.error.responseType\", \"message\": $context.error.messageString}"
  }
}

resource "aws_api_gateway_deployment" "this" {
  rest_api_id = aws_api_gateway_rest_api.this.id

  # Nuovo deployment ogni volta che cambia la definizione dell'API
  triggers = {
    redeployment = sha1(jsonencode([
      aws_api_gateway_resource.tip,
      aws_api_gateway_method.post_tip,
      aws_api_gateway_integration.lambda,
      aws_api_gateway_gateway_response.default_4xx,
    ]))
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "v1" {
  rest_api_id   = aws_api_gateway_rest_api.this.id
  deployment_id = aws_api_gateway_deployment.this.id
  stage_name    = "v1"
}

# --- API key + usage plan (throttling e quota giornaliera) ---
resource "aws_api_gateway_api_key" "tablets" {
  name = "${var.name}-tablets"
}

resource "aws_api_gateway_usage_plan" "tablets" {
  name = "${var.name}-tablets"

  api_stages {
    api_id = aws_api_gateway_rest_api.this.id
    stage  = aws_api_gateway_stage.v1.stage_name
  }

  throttle_settings {
    rate_limit  = var.api_rate_limit  # richieste/s in media
    burst_limit = var.api_burst_limit # picco momentaneo
  }

  quota_settings {
    limit  = var.api_daily_quota
    period = "DAY"
  }
}

resource "aws_api_gateway_usage_plan_key" "tablets" {
  key_id        = aws_api_gateway_api_key.tablets.id
  key_type      = "API_KEY"
  usage_plan_id = aws_api_gateway_usage_plan.tablets.id
}
