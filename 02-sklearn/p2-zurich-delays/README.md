# P2 – Ritardi trasporto pubblico Zurigo (studio)

**Contesto**: l'azienda di trasporti vuole una stima notturna dei ritardi attesi per il giorno successivo, per linea, fermata e fascia oraria, da usare nella pianificazione del personale e nelle comunicazioni ai passeggeri.

**Dataset**: `inria-soda/tabular-benchmark`, file `reg_cat/delays_zurich_transport.csv` — ritardi registrati di tram e bus di Zurigo (~5,47M righe, 12 feature, CSV ~300 MB).

**Target**: ritardo alla fermata (verificare nome e unità della colonna in EDA).

## Domande a cui rispondere
- Com'è distribuito il ritardo (code lunghe, valori negativi = anticipo)? Serve clipping o trasformazione del target?
- Quali feature contano di più (orario, giorno, linea, meteo se presente)?
- Se ci sono feature temporali, lo split train/test deve essere **temporale** e non casuale: verificarlo e motivarlo.
- Quanto migliorano le metriche passando da 100k righe al dataset completo? (Giustifica il training in cloud della sezione 03.)

## Note pratiche
- Il dataset completo pesa in RAM: in locale lavorare sul campione; per il full usare `dtype` ridotti (`float32`, `category`) e misurare la memoria.
- Le categorie ad alta cardinalità (es. fermate) vanno gestite nel one-hot (`min_frequency` / `handle_unknown="infrequent_if_exist"`).

## Struttura
```
notebooks/   01_eda.ipynb, 02_modeling.ipynb
src/         pipeline.py
data/        raw/ (non versionata)
artifacts/   model.joblib, metrics.json
```
