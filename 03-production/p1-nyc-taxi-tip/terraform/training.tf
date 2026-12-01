# Training: SageMaker Pipeline generata con l'SDK (pipeline/build_pipeline.py) e deployata qui.
#
#   Preprocess → Train → Evaluate → CheckRmse → Register (Model Registry)

locals {
  # Prodotto da `python pipeline/build_pipeline.py --env <env>` (il Makefile lo esegue prima di apply)
  manifest = jsondecode(file("${local.build_dir}/manifest.json"))

  sagemaker_arn = "arn:aws:sagemaker:${var.region}:${local.account_id}"
}

# --- Model Registry ---
resource "aws_sagemaker_model_package_group" "this" {
  model_package_group_name        = local.name
  model_package_group_description = "Mancia suggerita taxi NYC (${var.env})"
}

# --- Codice usato dai job (script degli step, sourcedir del training, pipeline.py della sezione 02) ---
# Il prefisso contiene l'hash del codice: ogni versione resta su un percorso diverso e immutabile.
resource "aws_s3_object" "code" {
  for_each = local.manifest.files

  bucket = module.artifacts_bucket.name
  key    = "${local.manifest.code_prefix}/${each.key}"
  source = "${path.module}/../${each.value}"
  etag   = filemd5("${path.module}/../${each.value}")
}

# --- Ruolo della pipeline e dei job che avvia (processing + training + registrazione) ---
data "aws_iam_policy_document" "pipeline" {
  statement {
    sid     = "ListBuckets"
    actions = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [
      module.raw_bucket.arn,
      module.processed_bucket.arn,
      module.artifacts_bucket.arn,
    ]
  }

  statement {
    sid     = "ReadWriteData"
    actions = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"]
    resources = [
      "${module.raw_bucket.arn}/*",
      "${module.processed_bucket.arn}/*",
      "${module.artifacts_bucket.arn}/*",
    ]
  }

  statement {
    sid = "RunJobs"
    actions = [
      "sagemaker:CreateProcessingJob",
      "sagemaker:DescribeProcessingJob",
      "sagemaker:StopProcessingJob",
      "sagemaker:CreateTrainingJob",
      "sagemaker:DescribeTrainingJob",
      "sagemaker:StopTrainingJob",
      "sagemaker:AddTags",
      "sagemaker:ListTags",
    ]
    resources = [
      "${local.sagemaker_arn}:processing-job/*",
      "${local.sagemaker_arn}:training-job/*",
    ]
  }

  statement {
    sid = "RegisterModels"
    actions = [
      # Lo step Register prova sempre a creare il gruppo (e prosegue se esiste già, come qui)
      "sagemaker:CreateModelPackageGroup",
      "sagemaker:CreateModelPackage",
      "sagemaker:DescribeModelPackage",
      "sagemaker:DescribeModelPackageGroup",
      "sagemaker:AddTags",
      "sagemaker:ListTags",
    ]
    resources = [
      "${local.sagemaker_arn}:model-package-group/${local.name}",
      "${local.sagemaker_arn}:model-package/${local.name}/*",
    ]
  }
}

module "pipeline_role" {
  source          = "../../modules/sagemaker-role"
  name            = "${local.name}-pipeline" # = names()["pipeline_role"] in build_pipeline.py
  policy_json     = data.aws_iam_policy_document.pipeline.json
  can_pass_itself = true
}

# --- Pipeline ---
resource "aws_sagemaker_pipeline" "training" {
  pipeline_name         = "${local.name}-training"
  pipeline_display_name = "${local.name}-training"
  pipeline_description  = "Preprocess, train, evaluate e registrazione del modello mancia taxi"
  role_arn              = module.pipeline_role.arn
  pipeline_definition   = file("${local.build_dir}/training-pipeline.json")

  depends_on = [aws_s3_object.code, aws_sagemaker_model_package_group.this]
}
