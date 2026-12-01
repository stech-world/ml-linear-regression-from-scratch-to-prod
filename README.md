# Linear Regression

## Struttura

```
linear-regression/
├── 01-from-scratch/        # algoritmo implementato a mano + esercizio su California Housing
├── 02-sklearn/
│   ├── p1-nyc-taxi-tip/    # studio in notebook del problema 1
│   └── p2-zurich-delays/   # studio in notebook del problema 2
└── 03-production/
    ├── p1-nyc-taxi-tip/    # inferenza real-time su AWS
    └── p2-zurich-delays/   # inferenza batch schedulata su AWS
```

## I due problemi

Entrambi i dataset vengono da [`inria-soda/tabular-benchmark`](https://huggingface.co/datasets/inria-soda/tabular-benchmark) su Hugging Face (dataset reali, già curati per task di regressione).

| | P1 – Mancia taxi NYC | P2 – Ritardi trasporto pubblico Zurigo |
|---|---|---|
| File HF | `reg_cat/nyc-taxi-green-dec-2016.csv` | `reg_cat/delays_zurich_transport.csv` |
| Righe | ~582k | ~5,47M |
| Feature | 16 | 12 |
| Target | importo della mancia | ritardo alla fermata |
| Caso d'uso | suggerire la mancia sul tablet di pagamento a fine corsa | stimare ogni notte i ritardi attesi del giorno dopo per linea/fermata |
| Produzione | **real-time** (endpoint + API) | **batch** (job schedulato + query su Athena) |

I due problemi sono scelti apposta per coprire i due pattern di serving più comuni.

## Ordine consigliato

1. `01-from-scratch` → capire cosa succede "dentro" `fit()`.
2. `02-sklearn/p1` e `02-sklearn/p2` → EDA, pipeline e scelta del modello.
3. `03-production/p1` e `03-production/p2` → riusare la pipeline della sezione 2 in cloud.
