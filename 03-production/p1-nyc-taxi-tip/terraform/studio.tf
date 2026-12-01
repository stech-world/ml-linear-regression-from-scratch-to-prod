# SageMaker Studio: l'interfaccia web per VEDERE pipeline (grafo, esecuzioni, log) e
# Model Registry (versioni, metriche, approvazione). Nella console "classica" non ci sono.
#
#   Console → SageMaker AI → Domains → linreg-p1-<env> → User profiles → studio-user → Launch → Studio
#   Poi: Pipelines (menu a sinistra) · Models → Registered models
#
# Costi: dominio e interfaccia di Studio sono gratuiti. Si paga solo se avvii un'app
# (JupyterLab, Code Editor...) e qualche centesimo per il disco EFS della home.
# Il dominio usa la VPC di default della regione (esiste in ogni account, salvo cancellazione).

data "aws_vpc" "default" {
  count   = var.studio_enabled ? 1 : 0
  default = true
}

data "aws_subnets" "default" {
  count = var.studio_enabled ? 1 : 0
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default[0].id]
  }
}

# --- Ruolo con cui Studio legge le risorse: sola lettura + approvazione modelli + avvio training ---
data "aws_iam_policy_document" "studio" {
  statement {
    sid       = "ReadArtifacts" # metriche di valutazione, report di drift
    actions   = ["s3:GetObject", "s3:ListBucket"]
    resources = [module.artifacts_bucket.arn, "${module.artifacts_bucket.arn}/*"]
  }

  statement {
    sid = "ReadJobLogs"
    actions = [
      "logs:DescribeLogGroups",
      "logs:DescribeLogStreams",
      "logs:GetLogEvents",
      "logs:FilterLogEvents",
    ]
    resources = ["*"]
  }

  statement {
    sid       = "ApproveModels"
    actions   = ["sagemaker:UpdateModelPackage"]
    resources = ["${local.sagemaker_arn}:model-package/${local.name}/*"]
  }

  statement {
    sid       = "RunTrainingPipeline"
    actions   = ["sagemaker:StartPipelineExecution", "sagemaker:StopPipelineExecution"]
    resources = ["${aws_sagemaker_pipeline.training.arn}", "${aws_sagemaker_pipeline.training.arn}/*"]
  }
}

module "studio_role" {
  count  = var.studio_enabled ? 1 : 0
  source = "../../modules/sagemaker-role"

  name        = "${local.name}-studio"
  policy_json = data.aws_iam_policy_document.studio.json
}

# Describe*/List* su tutte le risorse SageMaker: serve a Studio per mostrare pipeline e registro
resource "aws_iam_role_policy_attachment" "studio_read_only" {
  count      = var.studio_enabled ? 1 : 0
  role       = module.studio_role[0].name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSageMakerReadOnly"
}

# --- Dominio + utente ---
resource "aws_sagemaker_domain" "studio" {
  count = var.studio_enabled ? 1 : 0

  domain_name             = local.name
  auth_mode               = "IAM" # si entra dalla console AWS con il proprio utente
  vpc_id                  = data.aws_vpc.default[0].id
  subnet_ids              = data.aws_subnets.default[0].ids
  app_network_access_type = "PublicInternetOnly"

  default_user_settings {
    execution_role      = module.studio_role[0].arn
    studio_web_portal   = "ENABLED"
    default_landing_uri = "studio::"
  }

  # Con `terraform destroy` cancella anche il disco EFS delle home (nessun costo residuo)
  retention_policy {
    home_efs_file_system = "Delete"
  }
}

resource "aws_sagemaker_user_profile" "studio" {
  count = var.studio_enabled ? 1 : 0

  domain_id         = aws_sagemaker_domain.studio[0].id
  user_profile_name = "studio-user"
}
