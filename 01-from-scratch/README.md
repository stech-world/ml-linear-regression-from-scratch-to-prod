# 01 – Linear Regression from scratch

**Scopo esclusivamente didattico**: capire come si allena una regressione lineare con la discesa del gradiente. Solo NumPy (più matplotlib per i grafici).

## Riferimento

Partire da [patrickloeber/MLfromscratch – linear_regression.py](https://github.com/patrickloeber/MLfromscratch/blob/master/mlfromscratch/linear_regression.py): classe con `fit`/`predict`, pesi e bias inizializzati a zero, batch gradient descent con `lr` e `n_iters`. L'impostazione va bene e si tiene; va però adattata per funzionare su dati reali (vedi sotto).

## Requisiti

Tutto vive in un unico notebook: [`notebooks/linear_regression.ipynb`](notebooks/linear_regression.ipynb). Niente `src/` né `tests/`.

### Modello
- Classe `LinearRegression(lr=0.01, n_iters=1000, tol=None)` con `fit(X, y)` e `predict(X)`.
- **Commenti estesi** su ogni operazione e funzione NumPy: forma delle matrici, predizione `X·w + b`, loss MSE, derivazione di `dw` e `db`, passo di aggiornamento, significato di `lr`.
- Adattamenti rispetto al repo di partenza:
  - `loss_history_`: MSE a ogni iterazione, per plottare la convergenza.
  - `tol` opzionale: stop anticipato se la loss migliora meno di `tol`.
  - `fit_closed_form(X, y)`: soluzione con equazione normale (`np.linalg.lstsq`), per verificare che il GD converga agli stessi pesi.

### Preprocessing e metriche
- `StandardScaler` minimale (`fit`, `transform`, `inverse_transform`) e `train_test_split` con seed. Spiegare **perché** senza standardizzazione il GD diverge o converge lentissimo.
- `mse`, `rmse`, `mae`, `r2` implementate a mano.

### Controlli di correttezza (al posto dei test)
- Celle con `assert`: su dati sintetici `y = 3x₁ − 2x₂ + 5 + rumore` il modello ritrova i coefficienti (tolleranza 0.05); metriche confrontate con quelle di scikit-learn.

### Esercizio
Dataset medio: **California Housing** (20.640 righe, 8 feature, `sklearn.datasets.fetch_california_housing`).
1. Caricamento e breve EDA (distribuzioni, correlazioni con il target).
2. Split 80/20, standardizzazione fittata **solo sul train**.
3. Training con il modello from scratch; grafico della loss; prova di 3 learning rate diversi.
4. Valutazione sul test (RMSE, MAE, R²) e confronto con `sklearn.linear_model.LinearRegression`.
5. Previsioni su 5 case "nuove" inventate, con output in dollari leggibili.

## Criteri di completamento
- Il notebook gira dall'inizio alla fine senza errori (gli `assert` passano).
- Pesi del GD ≈ pesi in forma chiusa; R² sul test entro 0.01 da quello di scikit-learn.
- Ogni cella del notebook ha una breve spiegazione in markdown.

## Fuori scope
Regolarizzazione, mini-batch/SGD, feature polinomiali (eventuali estensioni future).
