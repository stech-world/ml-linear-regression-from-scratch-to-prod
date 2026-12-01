output "buckets" {
  value = {
    raw       = module.raw_bucket.name
    processed = module.processed_bucket.name
    artifacts = module.artifacts_bucket.name
  }
}

output "training_pipeline" {
  value = aws_sagemaker_pipeline.training.pipeline_name
}

output "model_package_group" {
  value = aws_sagemaker_model_package_group.this.model_package_group_name
}

output "endpoint_name" {
  value = one(module.serving[*].endpoint_name)
}

output "model_version" {
  description = "Versione del Model Registry attualmente servita."
  value       = one(module.serving[*].model_version)
}

output "api_url" {
  value = one(module.serving[*].api_url)
}

output "api_name" {
  value = one(module.serving[*].api_name)
}

output "api_key" {
  description = "Leggere con: terraform output -raw api_key"
  value       = one(module.serving[*].api_key)
  sensitive   = true
}

output "studio" {
  description = "Dove aprire SageMaker Studio"
  value = var.studio_enabled ? {
    domain_id = aws_sagemaker_domain.studio[0].id
    user      = aws_sagemaker_user_profile.studio[0].user_profile_name
    console   = "https://${var.region}.console.aws.amazon.com/sagemaker/home?region=${var.region}#/studio-landing"
  } : null
}

output "inference_image_repo" {
  description = "Repository ECR con l'immagine di inferenza (riempito da make mirror-image)"
  value       = aws_ecr_repository.inference.repository_url
}
