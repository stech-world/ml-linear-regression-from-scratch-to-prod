# P2 – Ritardi trasporto Zurigo (produzione, batch)

**Scenario**: ogni notte arriva su S3 il file delle corse pianificate per il giorno dopo; il sistema calcola il ritardo atteso per ciascuna e rende i risultati interrogabili dagli analisti.

## Requisiti

**Simulazione dei dati in arrivo**
- Il dataset è statico: tenere da parte una porzione (idealmente la più recente nel tempo) come "corse future", senza target.
- Uno script carica ogni giorno un nuovo file in `s3://<raw>/incoming/date=YYYY-MM-DD/`.

**Scoring batch**
- EventBridge Scheduler (ogni notte) → Step Functions → SageMaker **Batch Transform** con il modello approvato più recente.
- Output in Parquet su `s3://<processed>/predictions/date=YYYY-MM-DD/`.
- Tabella su Glue Data Catalog + Athena; query di esempio salvate (es. top 10 linee per ritardo medio atteso).
- SLA: 1M di righe elaborate in meno di 30 minuti.
- Il job deve essere idempotente: rieseguirlo sulla stessa data sovrascrive, non duplica.

**Retraining**
- SageMaker Pipeline sul dataset completo (~5,5M righe), lanciata una volta al mese da EventBridge.
- Il nuovo modello viene registrato solo se l'RMSE è migliore del modello in produzione.

**Monitoraggio**
- Fallimento di Step Functions o del job → SNS email.
- Metrica giornaliera su CloudWatch: numero di righe elaborate e ritardo medio previsto (per accorgersi di anomalie).

## Struttura
```
src/           train.py, preprocessing.py
pipeline/      definizione SageMaker Pipeline (SDK)
statemachine/  definizione Step Functions
terraform/     infrastruttura del problema
scripts/       simulazione file in arrivo, query Athena
```
