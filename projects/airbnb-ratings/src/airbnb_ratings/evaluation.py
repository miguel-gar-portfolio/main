"""Shared evaluation for regression, nominal, and ordinal formulations."""

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    cohen_kappa_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    r2_score,
    root_mean_squared_error,
)

# A priori Airbnb-style quality bands (not fitted on the histogram).
# Integer scores 0–79 share the low band; interval labels below are exact.
QUALITY_BIN_EDGES = [0, 79, 89, 94, 99, 100]

QUALITY_LABELS = [
    "[0, 79]",
    "(79, 89]",
    "(89, 94]",
    "(94, 99]",
    "(99, 100]"
]

def bin_scores(y, bin_edges=None, labels=None):
    if bin_edges is None:
        bin_edges = QUALITY_BIN_EDGES
    if labels is None:
        labels = QUALITY_LABELS
    return pd.cut(
        pd.Series(y),
        bins=bin_edges,
        labels=labels,
        include_lowest=True,
        ordered=True,
    )


def encode_classes(y_cat):
    s = pd.Series(y_cat)
    if not isinstance(s.dtype, pd.CategoricalDtype):
        s = pd.Series(
            pd.Categorical(s, categories=QUALITY_LABELS, ordered=True),
            index=s.index,
        )
    return s.cat.codes.to_numpy(dtype=int)


def train_class_score_means(y_score, y_class):
    """Map each class to the mean true score on the training set."""
    tmp = pd.DataFrame({"score": np.asarray(y_score), "cls": np.asarray(y_class)})
    means = tmp.groupby("cls")["score"].mean()
    return means.to_dict()


def class_index_to_score(pred_class, class_means, labels=None):
    pred = np.asarray(pred_class).astype(int)
    fallback = float(np.mean(list(class_means.values()))) if class_means else np.nan
    return np.array([class_means.get(int(c), fallback) for c in pred], dtype=float)


def scores_to_class_index(y_score, bin_edges=None, labels=None):
    binned = bin_scores(y_score, bin_edges=bin_edges, labels=labels)
    return encode_classes(binned)


def evaluate_all(
    y_true_score,
    y_true_class,
    y_pred_score,
    y_pred_class,
    model_name,
    n_classes=None,
):
    """
    Common protocol: MAE/RMSE/R² on 0–100, and class metrics on bin indices.

    ``y_true_class`` / ``y_pred_class`` are integer codes 0..K-1.
    """
    y_true_score = np.asarray(y_true_score, dtype=float)
    y_pred_score = np.asarray(y_pred_score, dtype=float)
    y_true_class = np.asarray(y_true_class, dtype=int)
    y_pred_class = np.asarray(y_pred_class, dtype=int)

    if n_classes is None:
        n_classes = int(max(y_true_class.max(), y_pred_class.max()) + 1)

    labels = list(range(n_classes))

    return {
        "model": model_name,
        "MAE": mean_absolute_error(y_true_score, y_pred_score),
        "RMSE": root_mean_squared_error(y_true_score, y_pred_score),
        "R2": r2_score(y_true_score, y_pred_score),
        "accuracy": accuracy_score(y_true_class, y_pred_class),
        "macro_F1": f1_score(
            y_true_class, y_pred_class, average="macro", labels=labels, zero_division=0
        ),
        "QWK": cohen_kappa_score(y_true_class, y_pred_class, weights="quadratic"),
        "class_MAE": mean_absolute_error(y_true_class, y_pred_class),
    }


def apply_temperature(proba, temperature):
    """Calibrate with temperature scaling: softmax(log P / T).

    T = 1 leaves probabilities unchanged (up to clipping). T > 1 flattens
    overconfident mass; T < 1 sharpens. Works from class probabilities
    (equivalent to scaling the implied logits).
    """
    temperature = float(temperature)
    if temperature <= 0:
        raise ValueError("temperature must be positive")
    proba = np.clip(np.asarray(proba, dtype=float), 1e-12, None)
    proba = proba / proba.sum(axis=1, keepdims=True)
    if np.isclose(temperature, 1.0):
        return proba
    logits = np.log(proba) / temperature
    logits -= logits.max(axis=1, keepdims=True)
    exp = np.exp(logits)
    return exp / exp.sum(axis=1, keepdims=True)


def tune_temperature(proba_val, y_val):
    """Pick T on validation by minimising NLL over the fixed 0.1–5.0 grid."""
    y_val = np.asarray(y_val, dtype=int)
    idx = np.arange(len(y_val))
    grid = np.unique(
        np.concatenate(
            [
                np.round(np.linspace(0.1, 1.0, 19), 3),
                np.round(np.linspace(1.1, 10.0, 80), 3),
            ]
        )
    )
    best_T, best_nll = 1.0, np.inf
    for T in grid:
        p = apply_temperature(proba_val, float(T))
        nll = float(-np.log(np.clip(p[idx, y_val], 1e-12, 1.0)).mean())
        if nll < best_nll:
            best_T, best_nll = float(T), nll
    return best_T, best_nll


def class_proba_to_expected_index(proba, temperature=1.0):
    """Round E[class | x] to an integer code.

    This optional ordinal summary is not the fallback used by
    ``predict_confidence_threshold``.
    """
    proba = apply_temperature(proba, temperature)
    n_classes = proba.shape[1]
    expected = proba @ np.arange(n_classes)
    return np.clip(np.rint(expected), 0, n_classes - 1).astype(int)

def predict_confidence_threshold(proba, t):
    """
    For each observation:

    1. Determine which classes pass their class-specific threshold.
    2. For eligible classes calculate:

           score = (p - t) / (1 - t)

    3. Select the eligible class with the largest normalized score.
    4. If no class passes its threshold, fall back to ordinary argmax.
    """

    proba = np.asarray(proba, dtype=float)
    t = np.asarray(t, dtype=float)

    n_samples, n_classes = proba.shape

    # Allow one shared threshold
    if t.ndim == 0:
        t = np.full(n_classes, float(t))

    elif t.shape != (n_classes,):
        raise ValueError(
            f"t must be scalar or shape {(n_classes,)}, "
            f"got {t.shape}"
        )

    # Avoid division by zero
    if np.any(t >= 1):
        raise ValueError("All thresholds must be < 1.")

    # -------------------------------
    # 1. Determine eligibility
    # -------------------------------

    eligible = proba >= t

    # -------------------------------
    # 2. Normalized excess over threshold
    # -------------------------------

    scores = (
        (proba - t)
        / (1 - t)
    )

    # Ineligible classes cannot win
    scores = np.where(
        eligible,
        scores,
        -np.inf
    )

    # -------------------------------
    # 3. Best eligible class
    # -------------------------------

    pred = scores.argmax(axis=1)

    # -------------------------------
    # 4. Nothing passed -> normal argmax
    # -------------------------------

    none_eligible = ~eligible.any(axis=1)

    pred[none_eligible] = (
        proba[none_eligible]
        .argmax(axis=1)
    )

    return pred.astype(int)


def _threshold_metric(y_true, y_pred, proba, metric):
    metric = str(metric).lower().replace("-", "_")
    if metric == "qwk":
        return cohen_kappa_score(y_true, y_pred, weights="quadratic")
    if metric not in {"f1", "f1_score", "macro_f1"}:
        raise ValueError("metric must be 'qwk' or 'macro_f1'")
    n_classes = proba.shape[1]
    return f1_score(
        y_true,
        y_pred,
        average="macro",
        labels=list(range(n_classes)),
        zero_division=0,
    )


def tune_confidence_threshold(
    proba_val,
    y_val,
    metric="f1_score",
    initial_threshold=0.1,
    final_threshold=0.91,
    step=0.01,
):
    """Tune the per-class threshold vector by coordinate ascent on validation.

    The grid is ``[initial_threshold, final_threshold)`` with spacing ``step``.
    ``metric`` accepts ``"qwk"`` (case-insensitive) or macro-F1 aliases.
    The resulting vector must be frozen before evaluating the test set.
    """

    proba_val = np.asarray(proba_val, dtype=float)
    y_val = np.asarray(y_val, dtype=int)

    n_classes = proba_val.shape[1]

    grid = np.round(
        np.arange(
            initial_threshold,
            final_threshold,
            step
        ),
        2
    )

    # Start with same threshold for every class
    t_vec = np.full(
        n_classes,
        initial_threshold,
        dtype=float
    )

    pred = predict_confidence_threshold(
        proba_val,
        t_vec
    )

    best_score = _threshold_metric(
        y_val,
        pred,
        proba_val,
        metric
    )

    improved = True

    while improved:

        improved = False

        for k in range(n_classes):

            best_threshold_k = t_vec[k]

            for candidate in grid:

                # Don't mutate the current best vector while testing
                candidate_t = t_vec.copy()
                candidate_t[k] = candidate

                pred = predict_confidence_threshold(
                    proba_val,
                    candidate_t
                )

                score = _threshold_metric(
                    y_val,
                    pred,
                    proba_val,
                    metric
                )

                if score > best_score + 1e-12:

                    best_score = float(score)
                    best_threshold_k = float(candidate)

                    improved = True

            t_vec[k] = best_threshold_k

    final_pred = predict_confidence_threshold(
        proba_val,
        t_vec
    )

    return t_vec, float(best_score), final_pred


def quality_error_breakdown(
    y_true_score,
    y_true_class,
    y_pred_score,
    y_pred_class,
    model_name,
    labels=None,
):
    """Per true-band error profile on the test set.

    ``true_mean`` and ``pred_mean`` are the reference values being compared:
    the average true score of the band versus the average score the model
    assigns to those same listings, so ``bias = pred_mean - true_mean``.
    Adjacent mistakes are ``|c - hat c| = 1``; far mistakes are
    ``|c - hat c| >= 2``.
    """
    if labels is None:
        labels = QUALITY_LABELS
    y_true_score = np.asarray(y_true_score, dtype=float)
    y_pred_score = np.asarray(y_pred_score, dtype=float)
    y_true_class = np.asarray(y_true_class, dtype=int)
    y_pred_class = np.asarray(y_pred_class, dtype=int)
    abs_cls = np.abs(y_true_class - y_pred_class)
    tmp = pd.DataFrame(
        {
            "band": pd.Categorical(
                [labels[i] for i in y_true_class],
                categories=list(labels),
                ordered=True,
            ),
            "true_score": y_true_score,
            "pred_score": y_pred_score,
            "score_err": np.abs(y_true_score - y_pred_score),
            "class_err": abs_cls,
        }
    )
    grouped = tmp.groupby("band", observed=False)
    out = pd.DataFrame(
        {
            "n": grouped.size(),
            "true_mean": grouped["true_score"].mean(),
            "pred_mean": grouped["pred_score"].mean(),
            "bias": grouped["pred_score"].mean() - grouped["true_score"].mean(),
            "MAE": grouped["score_err"].mean(),
            "class_MAE": grouped["class_err"].mean(),
            "accuracy": grouped["class_err"].apply(lambda s: float((s == 0).mean())),
            "adjacent_err": grouped["class_err"].apply(lambda s: float((s == 1).mean())),
            "far_err": grouped["class_err"].apply(lambda s: float((s >= 2).mean())),
        }
    )
    out.insert(0, "model", model_name)
    return out.round(4)


def quality_error_summary(
    models,
    y_true_score,
    y_true_class,
    labels=None,
    baseline=None,
):
    """Compact model comparison against an explicit reference model.

    ``baseline`` names the row used as the comparison point (default: the
    first model). ``vs_baseline_MAE`` and ``vs_baseline_class_MAE`` are the
    model minus that reference, so negative means better than the reference.
    ``MAE_<lowest band>`` is restricted to listings whose true band is the
    lowest one, which is where a global MAE tends to hide failures.
    """
    if labels is None:
        labels = QUALITY_LABELS
    y_true_score = np.asarray(y_true_score, dtype=float)
    y_true_class = np.asarray(y_true_class, dtype=int)
    low = y_true_class == 0
    rows = []
    for name, pred_score, pred_class in models:
        pred_score = np.asarray(pred_score, dtype=float)
        pred_class = np.asarray(pred_class, dtype=int)
        abs_cls = np.abs(y_true_class - pred_class)
        rows.append(
            {
                "model": name,
                "MAE": mean_absolute_error(y_true_score, pred_score),
                "class_MAE": mean_absolute_error(y_true_class, pred_class),
                "adjacent_err": float((abs_cls == 1).mean()),
                "far_err": float((abs_cls >= 2).mean()),
                f"MAE_{labels[0]}": (
                    mean_absolute_error(y_true_score[low], pred_score[low])
                    if low.any()
                    else np.nan
                ),
            }
        )

    table = pd.DataFrame(rows)
    if table.empty:
        return table

    if baseline is None:
        baseline = table.loc[0, "model"]
    if baseline not in set(table["model"]):
        raise ValueError(f"baseline {baseline!r} is not among the supplied models")

    ref = table.loc[table["model"] == baseline].iloc[0]
    table["vs_baseline_MAE"] = table["MAE"] - ref["MAE"]
    table["vs_baseline_class_MAE"] = table["class_MAE"] - ref["class_MAE"]
    table.attrs["baseline"] = baseline
    return table.round(4)


def comparison_table(rows):
    table = pd.DataFrame(rows)
    cols = ["model", "MAE", "RMSE", "R2", "QWK", "macro_F1", "class_MAE", "accuracy"]
    table = table[cols]
    return table.round(4)


def confusion(y_true_class, y_pred_class, labels=None):
    if labels is None:
        labels = QUALITY_LABELS
    codes = list(range(len(labels)))
    cm = confusion_matrix(y_true_class, y_pred_class, labels=codes)
    return pd.DataFrame(cm, index=labels, columns=labels)
