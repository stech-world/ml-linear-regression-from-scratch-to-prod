# 02 – Linear Regression con scikit-learn

Da qui in poi si usa `sklearn` (la sezione 01 era solo didattica). Ogni problema ha la sua cartella; questo file contiene i requisiti comuni.

## Requisiti comuni

**Dati**
- Download con la libreria `datasets`:
  `load_dataset("inria-soda/tabular-benchmark", data_files="reg_cat/<file>.csv")`
- Copia locale in `data/raw/` in formato Parquet, per non riscaricare ogni volta.
- In testa a ogni notebook un parametro `SAMPLE_SIZE` (default 100k righe, seed 42) per lavorare in locale; `None` = dataset completo.

**Codice**
- La pipeline (`Pipeline` + `ColumnTransformer`: imputazione, scaling, one-hot) è definita in `src/pipeline.py`, **non** solo nel notebook: verrà riusata identica nella sezione 03.
- Split train/validation/test fissato e documentato.

**Notebook**
- `01_eda.ipynb`: qualità dei dati, distribuzione del target, outlier, correlazioni, decisioni di pulizia motivate.
- `02_modeling.ipynb`:
  - baseline `DummyRegressor` (media) → `LinearRegression` → `Ridge` (alpha scelto con CV);
  - prova con target trasformato (`TransformedTargetRegressor`, es. log) se la distribuzione è asimmetrica;
  - metriche: RMSE, MAE, R² su test + 5-fold CV sul campione;
  - analisi dei residui e interpretazione dei coefficienti principali;
  - una cella finale "Limiti del modello lineare su questo problema".

**Output**
- `artifacts/model.joblib` e `artifacts/metrics.json` (metriche + versione dati + `SAMPLE_SIZE` usato).
- Il modello scelto deve battere la baseline in modo chiaro su RMSE.

## Problemi

| Cartella | Problema |
|---|---|
| [`p1-nyc-taxi-tip`](p1-nyc-taxi-tip/) | Stima della mancia nelle corse taxi di New York |
| [`p2-zurich-delays`](p2-zurich-delays/) | Stima dei ritardi del trasporto pubblico di Zurigo |
