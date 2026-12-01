# Endpoint SageMaker che serve una versione del Model Registry.
#
# AGGIORNAMENTO SENZA DOWNTIME: cambiando `model_package_arn` Terraform crea un NUOVO model e
# una NUOVA endpoint config (create_before_destroy), poi aggiorna l'endpoint esistente.
# SageMaker avvia le nuove istanze, sposta il traffico quando sono sane e solo dopo spegne
# le vecchie: l'endpoint risponde per tutto il tempo. Se le nuove istanze non partono,
# l'update fallisce e l'endpoint resta sulla configurazione precedente.
#
# ROLLBACK: rimettere in envs/<env>.tfvars.json l'ARN della versione precedente e rifare apply
# (stesso meccanismo, nella direzione opposta). Vedi README.

locals {
  serverless = var.endpoint_mode == "serverless"
  # Serverless Inference non supporta il data capture (e quindi il controllo del drift)
  data_capture  = !local.serverless
  variant       = "AllTraffic"
  model_version = reverse(split("/", var.model_package_arn))[0] # .../model-package/<gruppo>/<versione>
}

# --- Ruolo dell'endpoint: legge il modello, scrive le richieste catturate ---
data "aws_iam_policy_document" "endpoint" {
  statement {
    sid       = "ReadModelArtifacts"
    actions   = ["s3:GetObject"]
    resources = ["${var.artifacts_bucket_arn}/training/*"]
  }

  dynamic "statement" {
    for_each = local.data_capture ? [1] : []
    content {
      sid       = "WriteDataCapture"
      actions   = ["s3:PutObject"]
      resources = ["${var.artifacts_bucket_arn}/data-capture/*"]
    }
  }
}

module "endpoint_role" {
  source      = "../../../modules/sagemaker-role"
  name        = "${var.name}-endpoint"
  policy_json = data.aws_iam_policy_document.endpoint.json
}

resource "aws_cloudwatch_log_group" "endpoint" {
  name              = "/aws/sagemaker/Endpoints/${var.name}"
  retention_in_days = 30
}

# --- Model: punta alla versione del Model Registry ---
resource "aws_sagemaker_model" "this" {
  # Nome univoco per versione + configurazione, necessario per create_before_destroy
  name               = "${var.name}-v${local.model_version}-${substr(sha1(jsonencode([var.model_package_arn, module.endpoint_role.arn])), 0, 8)}"
  execution_role_arn = module.endpoint_role.arn

  primary_container {
    model_package_name = var.model_package_arn
    environment = {
      SAGEMAKER_PROGRAM          = "inference.py"
      SAGEMAKER_SUBMIT_DIRECTORY = "/opt/ml/model/code"
      # Su serverless il container gira come utente non root: il `pip install` del codice finisce
      # nella cartella utente, che il processo non vede → "No module named 'inference'".
      # Con PYTHONPATH Python trova inference.py direttamente nell'artefatto.
      PYTHONPATH    = "/opt/ml/model/code"
      MODEL_VERSION = local.model_version # restituito nel campo "model_version"
    }
  }

  lifecycle {
    create_before_destroy = true
  }
}

# --- Endpoint config: serverless (dev) o istanze (prod) ---
resource "aws_sagemaker_endpoint_configuration" "this" {
  name_prefix = "${var.name}-"

  production_variants {
    variant_name           = local.variant
    model_name             = aws_sagemaker_model.this.name
    initial_instance_count = local.serverless ? null : var.min_instances
    instance_type          = local.serverless ? null : var.instance_type

    dynamic "serverless_config" {
      for_each = local.serverless ? [1] : []
      content {
        memory_size_in_mb = var.serverless_memory_mb
        max_concurrency   = var.serverless_max_concurrency
      }
    }
  }

  dynamic "data_capture_config" {
    for_each = local.data_capture ? [1] : []
    content {
      enable_capture              = true
      initial_sampling_percentage = var.data_capture_percentage
      # File scritti in data-capture/<endpoint>/AllTraffic/AAAA/MM/GG/HH/*.jsonl
      destination_s3_uri = "s3://${var.artifacts_bucket_name}/data-capture"

      capture_options {
        capture_mode = "Input"
      }
      capture_options {
        capture_mode = "Output"
      }
      # Salva il JSON in chiaro (non base64): più facile da leggere e da analizzare
      capture_content_type_header {
        json_content_types = ["application/json"]
      }
    }
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_sagemaker_endpoint" "this" {
  name                 = var.name
  endpoint_config_name = aws_sagemaker_endpoint_configuration.this.name

  depends_on = [aws_cloudwatch_log_group.endpoint]
}

# --- Auto scaling (solo istanze): da min a max istanze in base alle invocazioni per istanza ---
resource "aws_appautoscaling_target" "endpoint" {
  count = local.serverless ? 0 : 1

  service_namespace  = "sagemaker"
  resource_id        = "endpoint/${aws_sagemaker_endpoint.this.name}/variant/${local.variant}"
  scalable_dimension = "sagemaker:variant:DesiredInstanceCount"
  min_capacity       = var.min_instances
  max_capacity       = var.max_instances
}

resource "aws_appautoscaling_policy" "endpoint" {
  count = local.serverless ? 0 : 1

  name               = "${var.name}-invocations-per-instance"
  policy_type        = "TargetTrackingScaling"
  service_namespace  = aws_appautoscaling_target.endpoint[0].service_namespace
  resource_id        = aws_appautoscaling_target.endpoint[0].resource_id
  scalable_dimension = aws_appautoscaling_target.endpoint[0].scalable_dimension

  target_tracking_scaling_policy_configuration {
    target_value = var.invocations_per_instance_target
    predefined_metric_specification {
      predefined_metric_type = "SageMakerVariantInvocationsPerInstance"
    }
    scale_out_cooldown = 60  # aggiunge istanze in fretta...
    scale_in_cooldown  = 300 # ...e le toglie con calma
  }
}
