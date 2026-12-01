# P1 – Mancia taxi NYC (studio)

**Contesto**: una compagnia di taxi vuole mostrare sul tablet di pagamento una mancia suggerita, calcolata sulla singola corsa invece della classica percentuale fissa.

**Dataset**: `inria-soda/tabular-benchmark`, file `reg_cat/nyc-taxi-green-dec-2016.csv` — corse dei taxi verdi di NYC, dicembre 2016 (~582k righe, 16 feature).

**Target**: importo della mancia (verificare nome e unità della colonna in EDA).

## Domande a cui rispondere
- Quanto pesano distanza, importo della corsa, orario e zona sulla mancia?
- Ci sono gruppi di corse in cui la mancia è sempre zero o non registrata? Vanno tenuti, filtrati o gestiti a parte? Motivare la scelta.
- Il modello lineare è abbastanza buono da usare in produzione rispetto a una regola fissa (es. 15% dell'importo)? Confrontarlo esplicitamente con questa regola.

## Vincoli che arrivano dalla produzione (sezione 03)
- Le feature usate devono essere disponibili **a fine corsa**, prima del pagamento (niente feature calcolate dopo).
- Definire lo schema di input della richiesta (nomi, tipi, range validi): servirà per la validazione dell'API.

## Struttura
```
notebooks/   01_eda.ipynb, 02_modeling.ipynb
src/         pipeline.py
data/        raw/ (non versionata)
artifacts/   model.joblib, metrics.json
```
