# Backend remoto: bucket creato da 03-production/bootstrap (output "tfstate_bucket").
bucket       = "linreg-tfstate-248581660709"
key          = "p1-nyc-taxi-tip/prod/terraform.tfstate"
region       = "eu-west-1"
encrypt      = true
use_lockfile = true # locking nativo su S3 (Terraform >= 1.10), niente DynamoDB
