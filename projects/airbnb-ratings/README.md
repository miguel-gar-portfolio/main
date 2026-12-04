# Airbnb Ratings

> Predicting the overall review rating of Airbnb Paris listings with XGBoost, comparing a regression, a nominal classifier and an ordinal (Frank–Hall) classifier.

## Problem statement

Can the overall guest rating (`review_scores_rating`, 0–100) of a listing be predicted from its characteristics alone? The score is highly skewed towards the top, so the target is also discretised into five a priori quality bands (edges 79, 89, 94, 99, 100). Three formulations are compared under the same evaluation protocol: a regression, a nominal multiclass classifier and an ordinal classifier. The goal is a model hosts and the sponsor can use to understand which listing features are associated with higher or lower perceived quality.

The assignment brief is in [`indicaciones.pdf`](indicaciones.pdf) and the dataset description in [`Descripción dataset Airbnb.pdf`](Descripción%20dataset%20Airbnb.pdf).

## Data

- **Source:** Kaggle [`mysarahmadbhat/airbnb-listings-reviews`](https://www.kaggle.com/datasets/mysarahmadbhat/airbnb-listings-reviews) (CC0 1.0). The course provides a UTF-8-normalised copy, since the raw Kaggle file has encoding problems.
- **Size:** `listings.csv` has about 250k rows and 33 columns (~162 MB); `reviews.csv` has about 5M rows and 4 columns (~256 MB). The analysis filters `city == "Paris"` (64,690 listings, 48,036 with an observed target) and does not use `reviews.csv`.
- See [`data/README.md`](data/README.md) for how to obtain/regenerate it.

## Approach

- **Preprocessing:** the partial review sub-scores are dropped as target leakage; amenities are expanded to binary variables, the host country is extracted from `host_location`, and missing-value indicators are added. Numeric missing values are left as `NaN` for XGBoost.
- **Split:** 80/10/10 train / validation / test.
- **Models (all XGBoost):** regression on the 0–100 score; nominal multiclass over the five bands; Frank–Hall ordinal classifier built from K−1 binary models P(Y > k).
- **Tuning and decision rule:** `RandomizedSearchCV` (5-fold) for regression and nominal, `GridSearchCV` per threshold for Frank–Hall. Classifiers are calibrated with temperature scaling and per-class confidence thresholds tuned for macro-F1 on validation.
- **Interpretation:** native XGBoost `pred_contribs` (SHAP-style) per band, plus mean contributions by Paris neighbourhood. These describe model behaviour and are not causal effects.
- **Code:** reusable logic lives in [`src/airbnb_ratings/`](src/airbnb_ratings/) (`preprocessing`, `modeling`, `evaluation`, `graphs`); the experiment is orchestrated in [`notebooks/01_airbnb_ratings.ipynb`](notebooks/01_airbnb_ratings.ipynb).

## Results

Test-set comparison:

| Model | MAE | QWK | Macro-F1 | Accuracy | Class MAE |
| --- | --- | --- | --- | --- | --- |
| Dummy median regression | 5.6349 | 0.0000 | 0.0909 | 0.2941 | 0.9532 |
| Dummy most-frequent classifier | 5.7768 | 0.0000 | 0.0909 | 0.2941 | 0.9532 |
| `xgb_regression` | **5.2429** | 0.2739 | 0.2445 | 0.3680 | **0.8458** |
| `xgb_nominal` | 7.4056 | 0.2832 | 0.3472 | 0.3911 | 1.0108 |
| `xgb_nominal_thr` (chosen) | 6.0708 | **0.2894** | **0.3521** | **0.4078** | 0.9236 |
| `frank_hall_xgb` | 8.2896 | 0.2489 | 0.2822 | 0.3435 | 1.1846 |
| `frank_hall_xgb_thr` | 6.9226 | 0.2402 | 0.3174 | 0.3720 | 1.0701 |

The nominal classifier with temperature scaling and thresholds is the selected model. The regression has the lowest MAE but a much lower macro-F1, so it is not preferred when predicting the quality band matters. Figures are exported to [`reports/figures/`](reports/figures/); the written reports (analysts and sponsor versions, Spanish and English, plus the defence slides) are in [`reports/memoria/`](reports/memoria/).

## How to run

```bash
uv sync
# place listings.csv in data/raw/ (see data/README.md)
uv run jupyter lab   # open notebooks/01_airbnb_ratings.ipynb
uv run pytest        # run the test suite
```

With `RUN_CV = False` the notebook loads tuned hyperparameters from `reports/cv_best_params.json`; set `RUN_CV = True` to re-run the search and regenerate it. To rebuild the reports, compile the `.tex` files in `reports/memoria/` (they read figures from `reports/figures/`).
