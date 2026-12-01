# P1 – Mancia taxi NYC (produzione, real-time)

**Scenario**: a fine corsa il tablet del taxi chiama un'API con i dati della corsa e riceve la mancia suggerita in tempo reale.

## Requisiti

**Serving**
- Modello approvato nel Model Registry → SageMaker Endpoint.
  - `dev`: Serverless Inference (costo zero a riposo).
  - `prod`: endpoint su istanza con auto scaling (min 1, max 3) su invocazioni per istanza.
- `inference.py` personalizzato: validazione input, output `{"suggested_tip": float, "model_version": str}`.

**API**
- API Gateway (REST) → Lambda → `InvokeEndpoint`.
- Autenticazione con API key + usage plan (throttling).
- Validazione dello schema di input definito nella sezione 02; errori 4xx chiari per input non validi.

**SLO e test**
- Latenza p95 < 200 ms lato API, error rate < 1%.
- Load test (es. Locust) a 50 richieste/s per 5 minuti, risultati salvati nel README.

**Monitoraggio**
- Data capture dell'endpoint su S3 + SageMaker Model Monitor (data quality) con schedule giornaliero.
- Allarmi CloudWatch su latenza, 5xx dell'endpoint e 5xx dell'API.

**Deploy**
- Aggiornamento del modello senza downtime (nuova endpoint config + update dell'endpoint), con rollback documentato.

### Scostamenti dai requisiti (e perché)

| Requisito | Cosa è stato fatto | Motivo |
|---|---|---|
| SageMaker Model Monitor | Job di drift **giornaliero proprio** (SageMaker Pipeline + Processing) con PSI per feature, report su S3, metriche e allarme CloudWatch | AWS [non apre più Model Monitor ai nuovi clienti](https://docs.aws.amazon.com/sagemaker/latest/dg/model-monitor-availability-change.html) e indica come sostituto analisi proprie + CloudWatch |
| Data capture in `dev` | Solo in `prod` | Serverless Inference [non supporta](https://docs.aws.amazon.com/sagemaker/latest/dg/serverless-endpoints.html) né data capture né Model Monitor |
| Container scikit-learn | Versione `1.4-2` (la più recente prebuilt) invece della 1.9 usata in locale | Il codice è testato con le stesse versioni del container (`make test`) |
| Immagine di inferenza | Copia dell'immagine sklearn di AWS in un repository ECR del progetto (`make mirror-image`) | Gli endpoint serverless scaricano l'immagine con l'identità del servizio SageMaker, che il repository di AWS non autorizza; nel nostro repository la policy la decidiamo noi (`terraform/inference_image.tf`) |

## Architettura

```mermaid
flowchart LR
    subgraph Training ["Training (SageMaker Pipeline)"]
        HF[(Hugging Face)] --> P[Preprocess] --> T[Train] --> E[Evaluate] --> C{RMSE ≤ soglia?}
        C -- sì --> R[(Model Registry)]
    end
    R -- "versione approvata<br/>(tfvars + terraform apply)" --> EP
    Tablet[Tablet taxi] -- "POST /tip + x-api-key" --> AG[API Gateway<br/>usage plan] --> L[Lambda<br/>validazione] --> EP[SageMaker Endpoint<br/>inference.py]
    EP -. data capture .-> S3[(S3 artifacts)]
    SCH[EventBridge Scheduler<br/>ogni giorno] --> D[Pipeline drift<br/>PSI vs baseline] --> S3
    D --> CW[CloudWatch<br/>metriche + allarmi] --> SNS[SNS email]
```

| Componente | Dove | Cosa fa |
|---|---|---|
| Bucket `raw` / `processed` / `artifacts` | `terraform/storage.tf` | Dataset originale, split Parquet, codice/modelli/data capture/report. Cifrati, versionati, privati, solo HTTPS |
| Pipeline di training | `pipeline/build_pipeline.py` → `terraform/training.tf` | Preprocess → Train → Evaluate → registrazione solo se RMSE ≤ `rmse_threshold` |
| Model Registry | `terraform/training.tf` | Una versione per training. `dev` approva in automatico, `prod` richiede approvazione manuale (arriva una mail) |
| Endpoint | `terraform/serving/endpoint.tf` | `dev` serverless · `prod` `ml.c5.large` con auto scaling 1–3 istanze e data capture |
| API | `terraform/serving/api.tf` | REST `POST /v1/tip`, API key, throttling e quota giornaliera, Lambda che valida e chiama l'endpoint |
| Allarmi | `terraform/serving/alarms.tf`, `terraform/alerts.tf` | Latenza p95 API, 5xx API (>1%), 5xx endpoint, latenza modello, drift, pipeline fallita, modello da approvare |
| Drift | `terraform/serving/drift.tf`, `pipeline/steps/drift.py` | Ogni mattina confronta le richieste delle ultime 24 h con la distribuzione del training |

**Come scorre il codice.** `train.py` importa la `pipeline.py` della sezione 02 e salva nell'artefatto del modello anche il codice di inferenza (`code/inference.py`, `schema.py`, `src/`) e la baseline del drift (`baseline.json`). L'artefatto è quindi autosufficiente: l'endpoint e il job di drift usano esattamente il codice con cui il modello è stato addestrato. `schema.py` è l'unica definizione dello schema di input ed è usato sia dalla Lambda sia dall'endpoint.

## Struttura
```
src/                train.py, inference.py, schema.py (validazione), monitoring.py (baseline/PSI), lambda/handler.py
pipeline/           build_pipeline.py (definizioni SDK) + steps/ (preprocess, evaluate, drift)
terraform/          infrastruttura del problema; envs/ = configurazione dev/prod; serving/ = endpoint + API;
                    inference_image.tf = repository ECR dell'immagine di inferenza; studio.tf = SageMaker Studio
scripts/            avvio pipeline, gestione registry, copia immagine in ECR, smoke test API, load test
tests/              test locali (nessuna risorsa AWS)
../bootstrap/       bucket dello state Terraform + budget (una volta per account)
../modules/         moduli riusabili: s3-bucket, sns-alerts, sagemaker-role
```

## Primo deploy, passo per passo

Prerequisiti: account AWS con credenziali configurate (`aws configure` o `aws sso login`, verificare con `aws sts get-caller-identity`), Terraform ≥ 1.10, [uv](https://docs.astral.sh/uv/). Regione: `eu-west-1`.

**0. Configurazione (una volta)**
- In `terraform/envs/dev.tfvars.json` e `prod.tfvars.json` sostituire `owner` e `alert_email`.
- `make venv` crea `.venv-deploy` con SageMaker SDK, boto3 e Locust.
- `make test` verifica tutto in locale (19 test Python con le versioni del container + 3 test Terraform con provider simulato).

**1. Bootstrap (una volta per account: budget + bucket dello state)**
```bash
cd ../bootstrap
terraform init
terraform apply -var="alert_email=tu@example.com" -var="owner=tuo-nome"
```
Copiare l'output `tfstate_bucket` in `terraform/envs/dev.backend.hcl` e `prod.backend.hcl` (al posto di `linreg-tfstate-<ACCOUNT_ID>`). Lo state del bootstrap resta in locale (`bootstrap/terraform.tfstate`): non cancellarlo.

**2. Infrastruttura di training**
```bash
make init  ENV=dev
make apply ENV=dev        # bucket, ruoli, SNS, Model Registry, pipeline, repository ECR. Nessun endpoint ancora.
make mirror-image ENV=dev # copia l'immagine sklearn nel repository ECR (Docker Desktop avviato, ~1-2 GB, una volta)
```
Confermare la mail di iscrizione SNS ("AWS Notification - Subscription Confirmation"), altrimenti gli allarmi non arrivano.

**3. Training**
```bash
make train ENV=dev        # ~15-20 min: download, training sul dataset completo, valutazione, registrazione
make models ENV=dev       # versioni, stato e RMSE sul test
```

**4. Deploy del modello (endpoint + API)**
```bash
make deploy-model ENV=dev VERSION=1   # scrive l'ARN in envs/dev.tfvars.json ed esegue terraform apply
make invoke ENV=dev                   # 200 con la mancia, 400 per input non valido, 403 senza chiave
```
La prima creazione dell'endpoint richiede qualche minuto. Esempio di chiamata manuale (il Makefile tiene una cartella `.terraform-<env>` per ambiente, da indicare anche nei comandi a mano):
```bash
export TF_DATA_DIR=.terraform-dev
curl -X POST "$(terraform -chdir=terraform output -raw api_url)" \
  -H "x-api-key: $(terraform -chdir=terraform output -raw api_key)" \
  -H "Content-Type: application/json" -d @scripts/sample_request.json
# {"suggested_tip": <importo>, "model_version": "1"}
```

**5. Produzione**: stessi passi con `ENV=prod`, con in più l'approvazione manuale tra training e deploy:
```bash
make init ENV=prod && make apply ENV=prod && make train ENV=prod
make models ENV=prod                     # controllare RMSE e confronto con la regola del 20%
make approve ENV=prod VERSION=1
make deploy-model ENV=prod VERSION=1
make load-test ENV=prod                  # vedi "Risultati del load test"
```

## Aggiornamento del modello e rollback

**Aggiornamento senza downtime.** `make deploy-model ENV=prod VERSION=<nuova>` cambia `model_package_arn` e fa `terraform apply`. Terraform crea un nuovo *model* e una nuova *endpoint config* (`create_before_destroy`) e aggiorna l'endpoint esistente. SageMaker avvia le nuove istanze, sposta il traffico solo quando sono sane, poi spegne le vecchie: l'API continua a rispondere per tutto il tempo. Se le nuove istanze non partono, l'aggiornamento fallisce e l'endpoint resta sulla versione precedente. Durante l'update gli allarmi restano attivi; `model_version` nella risposta indica quale versione ha servito ogni richiesta.

**Rollback** (modello nuovo peggiore, errori, drift inatteso):
```bash
make models ENV=prod                         # la versione in servizio è marcata "← in servizio"
make deploy-model ENV=prod VERSION=<precedente>
make invoke ENV=prod                         # verifica: model_version = versione precedente
```
È lo stesso meccanismo dell'aggiornamento, nella direzione opposta: nessun downtime. Facoltativo: rifiutare la versione difettosa, perché non venga rimessa in servizio per errore (`deploy` accetta solo versioni `Approved`):
```bash
.venv-deploy/bin/python scripts/model_registry.py approve --env prod <difettosa> --reject --note "motivo"
```

Nota: l'auto scaling non blocca l'update finché il tipo di istanza resta lo stesso. Per cambiare `instance_type` in `prod` conviene un apply in una finestra di basso traffico.

## Monitoraggio

| Allarme (SNS → email) | Condizione |
|---|---|
| `<nome>-api-latency-p95` | p95 della `Latency` di API Gateway > 200 ms per 3 minuti su 5 (in dev 5000 ms: cold start serverless) |
| `<nome>-api-5xx-rate` | > 1% di risposte 5xx in 5 minuti |
| `<nome>-endpoint-5xx` | almeno un `Invocation5XXErrors` dell'endpoint in 5 minuti |
| `<nome>-endpoint-model-latency-p95` | p95 della `ModelLatency` > 100 ms |
| `<nome>-data-drift` (solo prod) | almeno una feature con PSI > 0,2 rispetto al training |
| EventBridge | pipeline (training o drift) fallita · nuova versione in attesa di approvazione |

**Drift.** Ogni giorno alle 6:00 (ora italiana) la pipeline `<nome>-drift` legge le richieste catturate nelle ultime 24 ore, ricostruisce le feature con la stessa `add_features` del training e calcola il PSI di ogni feature e della mancia prevista rispetto a `baseline.json`. Report: `s3://<artifacts>/monitoring/drift/date=AAAA-MM-GG/report.json`. Metriche: namespace `linreg/p1` (`RecordsAnalyzed`, `DriftedFeatures`, `MaxPSI`). Con meno di 200 richieste nel giorno il confronto non viene fatto (troppo rumore). Per lanciarlo subito: `aws sagemaker start-pipeline-execution --pipeline-name linreg-p1-prod-drift`.

**Log.** Lambda: `/aws/lambda/<nome>-api` (una riga JSON per previsione con latenza e versione). Endpoint: `/aws/sagemaker/Endpoints/<nome>`. Job: `/aws/sagemaker/ProcessingJobs` e `/aws/sagemaker/TrainingJobs`.

## Risultati del load test

`make load-test ENV=prod`: 50 utenti Locust × 1 richiesta/s per 5 minuti. Lo script misura la latenza lato client e lato API (CloudWatch), poi stampa una tabella da incollare qui (è salvata anche in `build/loadtest/`).

> _Da compilare dopo il primo load test su `prod`._

## Costi (stima)

Prezzi indicativi on-demand in `eu-west-1`, da verificare sulla [pagina prezzi SageMaker](https://aws.amazon.com/sagemaker/pricing/) e con l'[AWS Pricing Calculator](https://calculator.aws/).

| Voce | Quando | Costo indicativo |
|---|---|---|
| Esecuzione della pipeline di training | ogni training (3 job `ml.m5.large` da pochi minuti) | ~0,05 $ |
| Endpoint serverless (dev) | solo durante le richieste | ~0 $ a riposo, centesimi per migliaia di richieste |
| **Endpoint `ml.c5.large` (prod)** | **24/7 finché esiste** | **~0,13 $/h ≈ 95 $/mese** (fino a ×3 con l'auto scaling) |
| API Gateway REST + Lambda | per richiesta | ~3,5 $ per milione di richieste; il load test (~15k richieste) costa centesimi |
| Job di drift giornaliero (prod) | 1 job da ~5 min al giorno | ~0,30 $/mese |
| Allarmi CloudWatch, S3, log | sempre | < 1 $/mese |

**Con il budget da 20 $/mese** `dev` può restare acceso, mentre `prod` va creato per il load test e distrutto subito dopo: una sessione di 2-3 ore costa meno di 1 $. Un endpoint `prod` dimenticato acceso supera il budget in circa 5 giorni, e l'avviso del budget arriva via email.

## Distruzione dell'ambiente

```bash
make destroy ENV=dev
```
Il comando, nell'ordine:
1. distrugge endpoint, API, allarmi e drift (`-target=module.serving`);
2. cancella le versioni del Model Registry (altrimenti il gruppo non si può eliminare);
3. distrugge tutto il resto.

In `prod` i bucket hanno `force_destroy_buckets = false` (protezione dei dati). Prima del destroy va messo `true` in `envs/prod.tfvars.json` e fatto `make apply ENV=prod`. Verifica finale: in console non devono restare endpoint (SageMaker → Inference → Endpoints) né bucket `linreg-p1-*`. I job di training e processing già eseguiti restano nello storico di SageMaker, ma non costano nulla. Bucket dello state e budget (bootstrap) si distruggono solo a fine esercizio, dopo p1 e p2: `cd ../bootstrap && terraform destroy` (il bucket va prima svuotato).

## Problemi noti

| Sintomo | Causa | Cosa fare |
|---|---|---|
| `Cannot create already existing endpoint` durante `apply` | La **prima** creazione dell'endpoint era fallita: l'endpoint in stato `Failed` occupa il nome e Terraform prova a creare il nuovo prima di cancellare il vecchio | `TF_DATA_DIR=.terraform-<env> terraform -chdir=terraform destroy -var-file=envs/<env>.tfvars.json -target='module.serving[0].aws_sagemaker_endpoint.this'`, poi `make apply ENV=<env>` |
| Endpoint `Failed` con `No module named 'inference'` nei log | Il container serverless gira come utente non root e non vede il codice installato con pip | Già risolto con `PYTHONPATH=/opt/ml/model/code` (`serving/endpoint.tf`, `build_pipeline.py`) |
| Endpoint `Failed`: il repository dell'immagine non concede `ecr:BatchGetImage` a `sagemaker.amazonaws.com` | Il modello usa l'immagine del repository di AWS | Usare una versione registrata dopo `make mirror-image` (immagine nel nostro ECR) |
| In `dev` la prima richiesta dopo qualche minuto di pausa risponde 503 (o impiega ~30 s) | Cold start dell'endpoint serverless: si spegne quando non è usato e il riavvio (immagine da 3,5 GB, avvio del server) dura ~30 s, al limite dei 29 s di API Gateway | Normale in dev ("costo zero a riposo"): riprovare dopo qualche secondo. `make invoke` lo fa da solo. In `prod` le istanze sono sempre accese e il problema non esiste |
| Qualsiasi endpoint `Failed` | Errore all'avvio del container | Log in CloudWatch: `/aws/sagemaker/Endpoints/<nome>` |

## Sviluppo

- Lo schema di input si cambia solo in `src/schema.py`, poi `make test`.
- Le modifiche a `02-sklearn/p1-nyc-taxi-tip/src/pipeline.py` entrano in produzione al successivo `make apply` + `make train`: il codice viene caricato su S3 con un prefisso che contiene il suo hash.
- `pipeline/build_pipeline.py` non crea nulla su AWS. Genera le definizioni in `build/<env>/` usando gli stessi nomi di Terraform (funzione `names()` ↔ `locals` in `terraform/main.tf`: se ne cambi uno, cambia anche l'altro).
- SageMaker Python SDK: si usa la v2 (`sagemaker<3`, API `sagemaker.workflow`), stabile e ancora supportata. La v3 riorganizza i moduli: la migrazione va fatta solo in `build_pipeline.py`.
