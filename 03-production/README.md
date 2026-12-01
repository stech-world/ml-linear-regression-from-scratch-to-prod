# 03 – Messa in produzione su AWS

Portare in produzione i modelli scikit-learn della sezione 02 **come se fosse un task reale**: dataset completo, infrastruttura riproducibile, monitoraggio e costi sotto controllo. Requisiti comuni qui; quelli specifici nelle cartelle dei problemi.

## Requisiti comuni

**Infrastruttura (Terraform)**
- Tutta l'infrastruttura AWS in Terraform; niente risorse create a mano da console.
- State remoto su S3 con locking; ambienti `dev` e `prod` separati (variabili/`tfvars`).
- Moduli riusabili tra i due problemi in `modules/` (bucket, ruoli IAM, ecc.) quando ha senso.
- Tag obbligatori su tutte le risorse: `project`, `problem`, `env`, `owner`.

**Dati e training**
- Bucket S3 `raw` / `processed` / `artifacts` con cifratura, versioning e accesso pubblico bloccato.
- Ingestione: SageMaker Processing Job che scarica il dataset completo da Hugging Face e scrive Parquet su S3, già diviso in train/validation/test.
- Training: SageMaker Training Job con container prebuilt scikit-learn (script mode). `train.py` importa la **stessa** `pipeline.py` della sezione 02.
- Orchestrazione con **SageMaker Pipelines**: processing → training → evaluation → condizione su RMSE → registrazione nel Model Registry (approvazione manuale prima del deploy in `prod`).
- Definizione della pipeline generata con il SageMaker Python SDK e deployata via Terraform (`aws_sagemaker_pipeline`).

**Operatività**
- Log e metriche su CloudWatch, allarmi su errori → SNS (email).
- IAM least privilege: un ruolo per ogni componente, nessuna credenziale nel codice.
- **AWS Budget** con allarme email (es. 20 €/mese) creato per primo.
- `terraform destroy` documentato e verificato a fine esercizio.

**Documentazione** (nel README di ogni problema, a lavoro finito)
- Diagramma dell'architettura, comandi per deploy/test/destroy, stima dei costi.

## Risorse condivise

| Cartella | Contenuto |
|---|---|
| [`bootstrap`](bootstrap/) | AWS Budget + bucket per lo state remoto di Terraform: da applicare **per primo**, una volta per account (istruzioni in `p1-nyc-taxi-tip/README.md`, passo 1) |
| [`modules`](modules/) | `s3-bucket` (cifrato, versionato, privato, solo HTTPS), `sns-alerts` (topic + email), `sagemaker-role` (ruolo IAM con i permessi comuni a ogni componente SageMaker) |

## Problemi

| Cartella | Pattern |
|---|---|
| [`p1-nyc-taxi-tip`](p1-nyc-taxi-tip/) | inferenza real-time via API |
| [`p2-zurich-delays`](p2-zurich-delays/) | inferenza batch schedulata |
