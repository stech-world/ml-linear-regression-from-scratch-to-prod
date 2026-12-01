# Serving: creato solo quando envs/<env>.tfvars.json indica una versione del Model Registry.
# Prima del primo training `model_package_arn` è null e questo modulo non crea nulla.

module "serving" {
  source = "./serving"
  count  = var.model_package_arn == null ? 0 : 1

  name       = local.name
  region     = var.region
  account_id = local.account_id

  model_package_arn               = var.model_package_arn
  endpoint_mode                   = var.endpoint_mode
  serverless_memory_mb            = var.serverless_memory_mb
  serverless_max_concurrency      = var.serverless_max_concurrency
  instance_type                   = var.instance_type
  min_instances                   = var.min_instances
  max_instances                   = var.max_instances
  invocations_per_instance_target = var.invocations_per_instance_target
  data_capture_percentage         = var.data_capture_percentage

  artifacts_bucket_name = module.artifacts_bucket.name
  artifacts_bucket_arn  = module.artifacts_bucket.arn
  alarm_topic_arn       = module.alerts.topic_arn

  api_rate_limit  = var.api_rate_limit
  api_burst_limit = var.api_burst_limit
  api_daily_quota = var.api_daily_quota

  lambda_source_dir         = "${path.module}/../src"
  build_dir                 = local.build_dir
  drift_pipeline_definition = file("${local.build_dir}/drift-pipeline.json")
  metric_namespace          = "${var.project}/${var.problem}" # = names()["metric_namespace"]
}
