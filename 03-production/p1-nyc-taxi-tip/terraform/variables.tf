# Valori per ambiente in envs/<env>.tfvars.json (letti anche dagli script Python).

# --- Identità e tag ---
variable "env" {
  type = string
  validation {
    condition     = contains(["dev", "prod"], var.env)
    error_message = "env deve essere dev o prod."
  }
}
variable "region" {
  type = string
}
variable "project" {
  type = string
}
variable "problem" {
  type = string
}
variable "owner" {
  type = string
}
variable "alert_email" {
  description = "Riceve allarmi, fallimenti della pipeline e richieste di approvazione dei modelli."
  type        = string
}
variable "force_destroy_buckets" {
  description = "true = `terraform destroy` svuota e cancella i bucket. Consigliato false in prod."
  type        = bool
}

# --- Training (usate da pipeline/build_pipeline.py e scripts/run_pipeline.py) ---
variable "sklearn_framework_version" {
  description = "Versione del container prebuilt scikit-learn di SageMaker."
  type        = string
}
variable "pipeline_instance_type" {
  type = string
}
variable "rmse_threshold" {
  description = "Il modello viene registrato solo se l'RMSE sul test è <= di questo valore."
  type        = number
}
variable "auto_approve_models" {
  description = "true = i modelli registrati sono già Approved (dev). false = approvazione manuale (prod)."
  type        = bool
}

# --- Serving ---
variable "model_package_arn" {
  description = "Versione del Model Registry da servire. null = nessun endpoint/API (prima del primo training)."
  type        = string
  default     = null
}
variable "endpoint_mode" {
  description = "serverless (costo zero a riposo, niente data capture) oppure instance (auto scaling, data capture, drift)."
  type        = string
  validation {
    condition     = contains(["serverless", "instance"], var.endpoint_mode)
    error_message = "endpoint_mode deve essere serverless o instance."
  }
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
  description = "Target dell'auto scaling: invocazioni al MINUTO per istanza (1000/min ≈ 17 richieste/s)."
  type        = number
}
variable "data_capture_percentage" {
  description = "Percentuale di richieste salvate su S3 (solo endpoint_mode = instance)."
  type        = number
}

# --- API ---
variable "api_rate_limit" {
  description = "Richieste/secondo consentite in media dal usage plan."
  type        = number
}
variable "api_burst_limit" {
  type = number
}
variable "api_daily_quota" {
  type = number
}

# --- SageMaker Studio ---
variable "studio_enabled" {
  description = "Crea il dominio SageMaker Studio per vedere pipeline e Model Registry da browser (gratuito a riposo)."
  type        = bool
  default     = true
}
