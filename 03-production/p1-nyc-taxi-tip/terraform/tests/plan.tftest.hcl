# Test con provider AWS simulato (mock): nessuna credenziale, nessuna risorsa reale creata.
#   terraform test -var-file=envs/dev.tfvars.json      (serve prima: make build ENV=dev e ENV=prod)

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_region" {
    defaults = { region = "eu-west-1" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{}" }
  }
  mock_data "aws_vpc" {
    defaults = { id = "vpc-0123456789abcdef0" }
  }
  mock_data "aws_subnets" {
    defaults = { ids = ["subnet-0123456789abcdef0"] }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::123456789012:role/mock" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:eu-west-1:123456789012:mock" }
  }
  mock_resource "aws_s3_bucket" {
    defaults = { arn = "arn:aws:s3:::mock" }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:eu-west-1:123456789012:log-group:mock" }
  }
  mock_resource "aws_sagemaker_endpoint" {
    defaults = { arn = "arn:aws:sagemaker:eu-west-1:123456789012:endpoint/mock" }
  }
  mock_resource "aws_sagemaker_pipeline" {
    defaults = { arn = "arn:aws:sagemaker:eu-west-1:123456789012:pipeline/mock" }
  }
  mock_resource "aws_lambda_function" {
    defaults = {
      arn        = "arn:aws:lambda:eu-west-1:123456789012:function:mock"
      invoke_arn = "arn:aws:apigateway:eu-west-1:lambda:path/2015-03-31/functions/arn:aws:lambda:eu-west-1:123456789012:function:mock/invocations"
    }
  }
  mock_resource "aws_api_gateway_rest_api" {
    defaults = { execution_arn = "arn:aws:execute-api:eu-west-1:123456789012:mock" }
  }
}

run "senza_modello_niente_serving" {
  command = apply # provider simulato: non crea nulla
  variables {
    model_package_arn = null # indipendente da cosa c'è nei tfvars
  }

  assert {
    condition     = length(module.serving) == 0
    error_message = "Senza model_package_arn non deve esistere alcun endpoint."
  }
  assert {
    condition     = module.artifacts_bucket.name == "linreg-p1-dev-artifacts-123456789012"
    error_message = "Il nome del bucket deve seguire la convenzione di build_pipeline.py."
  }
  assert {
    condition     = aws_sagemaker_pipeline.training.pipeline_name == "linreg-p1-dev-training"
    error_message = "Nome pipeline inatteso."
  }
  assert {
    condition     = output.studio.user == "studio-user"
    error_message = "Il dominio Studio con il suo utente deve esistere."
  }
}

run "dev_serverless" {
  command = apply # provider simulato: non crea nulla
  variables {
    model_package_arn = "arn:aws:sagemaker:eu-west-1:123456789012:model-package/linreg-p1-dev/7"
  }

  assert {
    condition     = module.serving[0].model_version == "7"
    error_message = "La versione va estratta dall'ARN del model package."
  }
  assert {
    condition     = module.serving[0].autoscaling == null
    error_message = "In dev (serverless) non c'è auto scaling a istanze."
  }
  assert {
    condition     = module.serving[0].data_capture_enabled == false && module.serving[0].drift_pipeline == null
    error_message = "Serverless non supporta il data capture: niente drift."
  }
  assert {
    condition     = output.api_url != null && endswith(output.api_url, "/tip")
    error_message = "L'API deve esporre /tip."
  }
}

run "prod_istanze_autoscaling_drift" {
  command = apply # provider simulato: non crea nulla
  variables {
    env               = "prod"
    endpoint_mode     = "instance"
    model_package_arn = "arn:aws:sagemaker:eu-west-1:123456789012:model-package/linreg-p1-prod/3"
  }

  assert {
    condition = module.serving[0].autoscaling == {
      resource_id = "endpoint/linreg-p1-prod/variant/AllTraffic"
      min         = 1
      max         = 3
    }
    error_message = "Auto scaling atteso: min 1, max 3 sulla variante AllTraffic."
  }
  assert {
    condition     = module.serving[0].data_capture_enabled && module.serving[0].drift_pipeline == "linreg-p1-prod-drift"
    error_message = "In prod data capture e controllo del drift devono essere attivi."
  }
  assert {
    condition     = output.model_version == "3"
    error_message = "MODEL_VERSION deve essere la versione del registry."
  }
}
