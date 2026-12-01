variable "name" {
  description = "Prefisso dei nomi (es. linreg-p1-dev). Endpoint e API prendono questo nome."
  type        = string
}
variable "region" {
  type = string
}
variable "account_id" {
  type = string
}

variable "model_package_arn" {
  description = "Versione approvata del Model Registry da servire."
  type        = string
}

variable "endpoint_mode" {
  type = string
}
variable "serverless_memory_mb" {
  type = number
}
variable "serverless_max_concurrency" {
  type = number
}
variable "instance_type" {
  type = string
}
variable "min_instances" {
  type = number
}
variable "max_instances" {
  type = number
}
variable "invocations_per_instance_target" {
  type = number
}
variable "data_capture_percentage" {
  type = number
}

variable "artifacts_bucket_name" {
  type = string
}
variable "artifacts_bucket_arn" {
  type = string
}
variable "alarm_topic_arn" {
  type = string
}

variable "api_rate_limit" {
  type = number
}
variable "api_burst_limit" {
  type = number
}
variable "api_daily_quota" {
  type = number
}

variable "lambda_source_dir" {
  description = "Cartella src/ del progetto (contiene lambda/handler.py e schema.py)."
  type        = string
}
variable "build_dir" {
  description = "Dove scrivere lo zip della Lambda."
  type        = string
}
variable "drift_pipeline_definition" {
  description = "JSON della pipeline di drift generato da build_pipeline.py."
  type        = string
}
variable "metric_namespace" {
  description = "Namespace CloudWatch delle metriche di drift (= names()['metric_namespace'] in build_pipeline.py)."
  type        = string
}
variable "drift_schedule" {
  description = "Quando gira il controllo del drift (fuso Europe/Rome)."
  type        = string
  default     = "cron(0 6 * * ? *)"
}
