# Repository ECR con l'immagine di INFERENZA (copia dell'immagine prebuilt sklearn di AWS).
#
# Perché: gli endpoint SERVERLESS scaricano l'immagine con l'identità del servizio
# (sagemaker.amazonaws.com), non con il ruolo IAM dell'endpoint. Il repository di AWS
# sagemaker-scikit-learn non concede quel permesso, e la sua policy la può cambiare solo AWS.
# In un repository NOSTRO la policy la decidiamo noi.
#
# L'immagine si copia con:  make mirror-image ENV=<env>   (Docker avviato, una volta per versione)
# Training e processing continuano a usare l'immagine di AWS (la scaricano con il ruolo della pipeline).

resource "aws_ecr_repository" "inference" {
  name                 = "${local.name}-sklearn" # = names()["inference_repo"] in build_pipeline.py
  image_tag_mutability = "MUTABLE"               # rilanciare mirror-image sovrascrive lo stesso tag
  force_delete         = var.force_destroy_buckets

  image_scanning_configuration {
    scan_on_push = true # analisi delle vulnerabilità a ogni push (gratuita, base)
  }
}

data "aws_iam_policy_document" "inference_repo" {
  statement {
    sid     = "AllowSageMakerServiceToPull"
    actions = ["ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage", "ecr:BatchCheckLayerAvailability"]
    principals {
      type        = "Service"
      identifiers = ["sagemaker.amazonaws.com"]
    }
  }
}

resource "aws_ecr_repository_policy" "inference" {
  repository = aws_ecr_repository.inference.name
  policy     = data.aws_iam_policy_document.inference_repo.json
}

# Tiene solo le ultime 5 immagini (es. dopo cambi di versione del container)
resource "aws_ecr_lifecycle_policy" "inference" {
  repository = aws_ecr_repository.inference.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Mantieni le ultime 5 immagini"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 5 }
      action       = { type = "expire" }
    }]
  })
}
