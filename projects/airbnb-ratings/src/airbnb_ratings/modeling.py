"""Model helpers: XGBoost early stopping, Frank–Hall ordinal, OrderedModel."""

import numpy as np
import pandas as pd
from sklearn.utils.class_weight import compute_sample_weight
from xgboost import XGBClassifier, XGBRegressor

try:
    from statsmodels.miscmodels.ordinal_model import OrderedModel
except ImportError:  # pragma: no cover
    OrderedModel = None


def fit_xgb_early_stopping(
    model,
    X_train,
    y_train,
    X_val,
    y_val,
    rounds=50,
    sample_weight=None,
):
    """Fit XGBoost with early stopping in a way compatible with 2.x and 3.x."""
    fit_kwargs = {
        "eval_set": [(X_val, y_val)],
        "verbose": False,
    }
    if sample_weight is not None:
        fit_kwargs["sample_weight"] = sample_weight

    try:
        from xgboost.callback import EarlyStopping

        model.fit(
            X_train,
            y_train,
            callbacks=[EarlyStopping(rounds=rounds, save_best=True)],
            **fit_kwargs,
        )
        return model
    except TypeError:
        pass

    model.set_params(early_stopping_rounds=rounds)
    model.fit(X_train, y_train, **fit_kwargs)
    return model


def balanced_sample_weight(y):
    return compute_sample_weight(class_weight="balanced", y=y)


class FrankHallOrdinal:
    """
    Frank and Hall (2001) ordinal reduction:
    K-1 binary classifiers estimating P(Y > k).

    Each binary classifier can use its own hyperparameters,
    balanced sample weights and validation early stopping.
    """

    def __init__(
        self,
        base_params=None,
        threshold_params=None,
        early_stopping_rounds=50
    ):
        self.base_params = dict(base_params or {})
        self.threshold_params = threshold_params or {}
        self.early_stopping_rounds = early_stopping_rounds

        self.models_ = []
        self.n_classes_ = None


    def fit(self, X_train, y_train, X_val, y_val):

        y_train = np.asarray(y_train, dtype=int)
        y_val = np.asarray(y_val, dtype=int)

        self.n_classes_ = int(
            max(y_train.max(), y_val.max()) + 1
        )

        self.models_ = []

        for k in range(self.n_classes_ - 1):

            # ------------------------------------------------
            # Frank-Hall binary target: P(Y > k)
            # ------------------------------------------------

            y_bin_tr = (y_train > k).astype(int)
            y_bin_va = (y_val > k).astype(int)


            # ------------------------------------------------
            # Parameters for this threshold
            # ------------------------------------------------

            params = {
                "objective": "binary:logistic",
                "tree_method": "hist",
                "enable_categorical": True,
                "eval_metric": "logloss",
                "random_state": 42,
                "n_jobs": -1,
                **self.base_params,
                **self.threshold_params.get(str(k), {})
            }


            # ------------------------------------------------
            # Model
            # ------------------------------------------------

            clf = XGBClassifier(**params)

            sw = balanced_sample_weight(y_bin_tr)

            fit_xgb_early_stopping(
                clf,
                X_train,
                y_bin_tr,
                X_val,
                y_bin_va,
                rounds=self.early_stopping_rounds,
                sample_weight=sw,
            )

            self.models_.append(clf)

        return self
        
    def predict_proba(self, X):
        n = len(X)
        kmax = self.n_classes_
        p_gt = np.column_stack([m.predict_proba(X)[:, 1] for m in self.models_])
        p_gt = np.clip(p_gt, 0.0, 1.0)

        proba = np.zeros((n, kmax))
        proba[:, 0] = 1.0 - p_gt[:, 0]
        for k in range(1, kmax - 1):
            proba[:, k] = p_gt[:, k - 1] - p_gt[:, k]
        proba[:, -1] = p_gt[:, -1]
        proba = np.clip(proba, 0.0, None)
        row_sum = proba.sum(axis=1, keepdims=True)
        row_sum = np.where(row_sum == 0, 1.0, row_sum)
        return proba / row_sum

    def predict(self, X):
        return self.predict_proba(X).argmax(axis=1)


def design_matrix_for_ordered(X, dummy_cols=None, drop_first=True):
    """Numeric + one-hot subset for OrderedModel (no native categoricals)."""
    X = X.copy()
    if dummy_cols is None:
        dummy_cols = [
            c
            for c in X.columns
            if str(X[c].dtype) in ("category", "object")
            or isinstance(X[c].dtype, pd.CategoricalDtype)
        ]
    for c in dummy_cols:
        if isinstance(X[c].dtype, pd.CategoricalDtype):
            X[c] = X[c].cat.remove_unused_categories()
    keep_num = [c for c in X.columns if c not in dummy_cols]
    numeric = X[keep_num].apply(pd.to_numeric, errors="coerce")
    dummies = pd.get_dummies(X[dummy_cols], drop_first=drop_first, dummy_na=False)
    out = pd.concat([numeric, dummies], axis=1).astype(float)
    out = out.replace([np.inf, -np.inf], np.nan).fillna(0.0)
    nunique = out.nunique(dropna=False)
    out = out.loc[:, nunique > 1]
    std = out.std(numeric_only=True)
    out = out.loc[:, std[std > 1e-12].index]
    return out


def fit_ordered_logit(X_train, y_train, X_val=None, y_val=None):
    """Fit the compact cumulative-logit benchmark on training rows only.

    ``X_val`` and ``y_val`` are retained for API compatibility but are not used
    by statsmodels' ``OrderedModel``. Validation is applied later to probability
    calibration and per-class threshold selection.
    """
    if OrderedModel is None:
        raise ImportError("statsmodels OrderedModel is not available")

    preferred_num = [
        "accommodates",
        "bedrooms",
        "price",
        "host_experience",
        "host_response_rate",
        "host_acceptance_rate",
        "host_total_listings_count",
        "minimum_nights",
        "host_is_superhost",
        "instant_bookable",
        "latitude",
        "longitude",
    ]
    preferred_cat = ["room_type", "host_response_time"]
    num_cols = [c for c in preferred_num if c in X_train.columns]
    cat_cols = [c for c in preferred_cat if c in X_train.columns]
    miss_cols = [c for c in X_train.columns if c.endswith("_missing")][:8]
    keep = num_cols + cat_cols + miss_cols
    drop_high = [c for c in X_train.columns if c not in keep]
    X_tr = X_train[keep]
    X_design = design_matrix_for_ordered(X_tr, dummy_cols=cat_cols)
    nunique = X_design.nunique(dropna=False)
    X_design = X_design.loc[:, nunique > 1]
    y = pd.Series(np.asarray(y_train).astype(int), index=X_design.index)

    model = OrderedModel(y, X_design, distr="logit", hasconst=False)
    result = model.fit(method="bfgs", disp=False, maxiter=200)
    return result, cat_cols, drop_high, X_design.columns


def predict_ordered_logit(result, X, compact_cols, drop_high, train_columns):
    keep = [c for c in X.columns if c not in drop_high]
    X = X[keep]
    dummy_cols = [c for c in compact_cols if c in X.columns]
    X_design = design_matrix_for_ordered(X, dummy_cols=dummy_cols)
    X_design = X_design.reindex(columns=train_columns, fill_value=0.0)
    proba = np.asarray(result.predict(X_design))
    pred = proba.argmax(axis=1)
    return pred, proba


def make_regressor(params=None):
    base = {
        "objective": "reg:squarederror",
        "tree_method": "hist",
        "enable_categorical": True,
        "random_state": 42,
        "n_jobs": -1,
    }
    if params:
        base.update(params)
    return XGBRegressor(**base)


def make_classifier(n_classes, params=None):
    base = {
        "objective": "multi:softprob",
        "num_class": n_classes,
        "tree_method": "hist",
        "enable_categorical": True,
        "eval_metric": "mlogloss",
        "random_state": 42,
        "n_jobs": -1,
    }
    if params:
        base.update(params)
    return XGBClassifier(**base)
