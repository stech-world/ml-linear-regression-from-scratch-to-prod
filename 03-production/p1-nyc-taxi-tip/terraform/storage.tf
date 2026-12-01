# raw        copia originale del dataset scaricato da Hugging Face
# processed  train / validation / test in Parquet (uno per esecuzione della pipeline)
# artifacts  codice, modelli, valutazioni, data capture dell'endpoint, report di drift

module "raw_bucket" {
  source        = "../../modules/s3-bucket"
  name          = "${local.name}-raw-${local.account_id}"
  force_destroy = var.force_destroy_buckets
}

module "processed_bucket" {
  source        = "../../modules/s3-bucket"
  name          = "${local.name}-processed-${local.account_id}"
  force_destroy = var.force_destroy_buckets
}

module "artifacts_bucket" {
  source        = "../../modules/s3-bucket"
  name          = "${local.name}-artifacts-${local.account_id}"
  force_destroy = var.force_destroy_buckets
  # Le richieste catturate crescono ogni giorno: si tengono 90 giorni
  expire_prefixes = { "data-capture/" = 90 }
}
