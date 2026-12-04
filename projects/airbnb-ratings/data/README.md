# Data

This folder is intentionally empty in version control — only `.gitkeep` placeholders are tracked (see the root [`.gitignore`](../../../.gitignore)). Never commit real datasets here.

## raw/

Source: Kaggle [`mysarahmadbhat/airbnb-listings-reviews`](https://www.kaggle.com/datasets/mysarahmadbhat/airbnb-listings-reviews), licensed CC0 1.0. The course provides a UTF-8-normalised copy of the files; the raw Kaggle download has encoding problems, so use the course copy. Place both files here (they stay untracked):

| File | Size | Rows | Columns | Notes |
| --- | --- | --- | --- | --- |
| `listings.csv` | ~162 MB | ~250k | 33 | One row per listing; the notebook keeps `city == "Paris"` |
| `reviews.csv` | ~256 MB | ~5M | 4 | Linked to listings by `listing_id`; not used by the notebook |

Only `data/raw/listings.csv` is required to run the notebook. A description of the columns is in [`Descripción dataset Airbnb.pdf`](../Descripción%20dataset%20Airbnb.pdf).

## interim/

Not used. The notebook filters and transforms the data in memory.

## processed/

Not used. Splits and features are rebuilt in the notebook from `data/raw/listings.csv`.
