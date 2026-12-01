"""Pipeline di P1 (mancia taxi NYC), condivisa tra il notebook di modeling e la produzione.

Input: un DataFrame con le colonne `INPUT_FIELDS` (i campi che l'API riceve a fine
corsa, prima del pagamento). Output: la mancia stimata in dollari.

    campi grezzi ──► add_features ──► ColumnTransformer ──► regressore
                     (durata,          (imputazione,
                      giorno sett.,     clipping, scaling,
                      log importo)      one-hot)
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, OneToOneFeatureMixin, TransformerMixin
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

TARGET = "tip_usd"  # mancia in $

# Campi disponibili a fine corsa, prima del pagamento (schema API, 01_eda §12).
INPUT_FIELDS = [
    "VendorID",
    "RatecodeID",
    "trip_type",
    "store_and_fwd_flag",
    "extra",
    "mta_tax",
    "improvement_surcharge",
    "passenger_count",
    "tolls_amount",
    "amount_before_tip",
    "lpep_pickup_datetime_day",
    "lpep_pickup_datetime_hour",
    "lpep_pickup_datetime_minute",
    "lpep_dropoff_datetime_day",
    "lpep_dropoff_datetime_hour",
    "lpep_dropoff_datetime_minute",
]

NUMERIC_FEATURES = [
    "amount_before_tip",
    "log_amount_before_tip",  # la mancia è ~ una percentuale dell'importo
    "tolls_amount",
    "duration_min",           # proxy della distanza (non presente nel dataset)
    "passenger_count",
]
CATEGORICAL_FEATURES = [
    "RatecodeID",             # proxy della zona (tariffe aeroportuali)
    "trip_type",
    "VendorID",
    "extra",
    "mta_tax",
    "improvement_surcharge",
    "pickup_weekday",
    "pickup_hour",            # categorica: l'effetto dell'ora non è lineare
]

MIN_PER_DAY = 24 * 60
DEC_2016_FIRST_WEEKDAY = 3   # 1 dicembre 2016 = giovedì (0 = lunedì)
MIN_CATEGORY_FREQ = 0.001    # modalità sotto lo 0,1% → raggruppate in "infrequent"


def _minutes_from_month_start(X: pd.DataFrame, prefix: str) -> pd.Series:
    return (
        (X[f"{prefix}_day"] - 1) * MIN_PER_DAY
        + X[f"{prefix}_hour"] * 60
        + X[f"{prefix}_minute"]
    )


def add_features(X: pd.DataFrame) -> pd.DataFrame:
    """Feature derivate dai campi grezzi. Funzione pura: stessa logica in training e in produzione."""
    X = X.copy()
    duration = _minutes_from_month_start(X, "lpep_dropoff_datetime") - _minutes_from_month_start(
        X, "lpep_pickup_datetime"
    )
    # Corsa a cavallo di fine mese: il drop-off cade a gennaio (giorno 1)
    duration = duration.where(duration > -20 * MIN_PER_DAY, duration + 31 * MIN_PER_DAY)

    X["duration_min"] = duration
    X["pickup_weekday"] = (DEC_2016_FIRST_WEEKDAY + X["lpep_pickup_datetime_day"] - 1) % 7
    X["pickup_hour"] = X["lpep_pickup_datetime_hour"]
    X["log_amount_before_tip"] = np.log1p(X["amount_before_tip"].clip(lower=0))
    return X


class QuantileClipper(OneToOneFeatureMixin, TransformerMixin, BaseEstimator):
    """Taglia ogni colonna ai quantili [lower, upper] imparati sul train.

    Riduce la leva dei valori estremi (ma validi) senza togliere righe; in produzione
    applica gli stessi limiti appresi in training.
    """

    def __init__(self, lower: float = 0.001, upper: float = 0.999):
        self.lower = lower
        self.upper = upper

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=float)
        self.n_features_in_ = X.shape[1]
        self.lower_ = np.nanquantile(X, self.lower, axis=0)
        self.upper_ = np.nanquantile(X, self.upper, axis=0)
        return self

    def transform(self, X):
        return np.clip(np.asarray(X, dtype=float), self.lower_, self.upper_)


def build_preprocessor() -> Pipeline:
    numeric = Pipeline([
        ("impute", SimpleImputer(strategy="median")),
        ("clip", QuantileClipper()),
        ("scale", StandardScaler()),
    ])
    categorical = Pipeline([
        ("impute", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(
            # Toglie la prima modalità di ogni feature (riferimento): senza, le colonne
            # one-hot + intercetta sono collineari e i coefficienti non si interpretano.
            drop="first",
            handle_unknown="infrequent_if_exist",
            min_frequency=MIN_CATEGORY_FREQ,
            sparse_output=False,
        )),
    ])
    columns = ColumnTransformer([
        ("num", numeric, NUMERIC_FEATURES),
        ("cat", categorical, CATEGORICAL_FEATURES),
    ])
    return Pipeline([
        ("features", FunctionTransformer(add_features)),
        ("columns", columns),
    ])


def build_pipeline(regressor, log_target: bool = True):
    """Pipeline completa: preprocessing + regressore.

    Con `log_target=True` il modello impara log1p(mancia) e `predict` restituisce
    direttamente dollari (expm1), grazie a `TransformedTargetRegressor`.
    """
    model = Pipeline([("prep", build_preprocessor()), ("reg", regressor)])
    if not log_target:
        return model
    return TransformedTargetRegressor(
        regressor=model, func=np.log1p, inverse_func=np.expm1, check_inverse=False
    )


def feature_names(fitted_model) -> np.ndarray:
    """Nomi delle colonne in uscita dal preprocessing (per leggere i coefficienti)."""
    pipe = fitted_model.regressor_ if hasattr(fitted_model, "regressor_") else fitted_model
    return pipe.named_steps["prep"].named_steps["columns"].get_feature_names_out()


def linear_coefficients(fitted_model) -> pd.Series:
    """Coefficienti del regressore lineare finale, indicizzati per nome della feature."""
    pipe = fitted_model.regressor_ if hasattr(fitted_model, "regressor_") else fitted_model
    return pd.Series(pipe.named_steps["reg"].coef_, index=feature_names(fitted_model))
