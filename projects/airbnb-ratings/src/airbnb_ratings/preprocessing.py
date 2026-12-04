import re
import unicodedata

import pandas as pd
import pycountry
from sklearn.model_selection import train_test_split


def split_dataset(
    df,
    target,
    train_size=0.7,
    val_size=0.15,
    test_size=0.15,
    stratify=True,
    random_state=42,
    stratify_col=None,
    stratify_values=None,
):
    """
    Split a dataset into train, validation, and test sets.

    If ``stratify`` is True, use ``stratify_values`` (aligned to ``df.index``),
    else ``stratify_col`` on ``df``, else the target column.

    Defaults are general-purpose 70/15/15. The TFM notebook explicitly passes
    80/10/10 and stratifies on its five a priori quality bands.
    """
    if abs(train_size + val_size + test_size - 1.0) > 1e-8:
        raise ValueError("train_size + val_size + test_size must equal 1.")

    X = df.drop(columns=target)
    y = df[target]

    if stratify:
        if stratify_values is not None:
            strat = pd.Series(stratify_values).loc[df.index]
        elif stratify_col is not None:
            strat = df[stratify_col]
        else:
            strat = y
    else:
        strat = None

    X_train, X_temp, y_train, y_temp = train_test_split(
        X,
        y,
        train_size=train_size,
        stratify=strat,
        random_state=random_state,
    )

    relative_test_size = test_size / (val_size + test_size)
    if stratify:
        strat = strat.loc[X_temp.index]
    else:
        strat = None

    X_val, X_test, y_val, y_test = train_test_split(
        X_temp,
        y_temp,
        test_size=relative_test_size,
        stratify=strat,
        random_state=random_state,
    )

    print(f"Train set: {X_train.shape}, {y_train.shape}")
    print(f"Validation set: {X_val.shape}, {y_val.shape}")
    print(f"Test set: {X_test.shape}, {y_test.shape}")

    return X_train, X_val, X_test, y_train, y_val, y_test


def normalize_text(x):
    if pd.isna(x):
        return None

    x = unicodedata.normalize("NFKC", str(x))
    return x.strip()


manual_locations = {
    "UK": "United Kingdom",
    "Royaume uni": "United Kingdom",
    "USA": "United States",
    "Russia": "Russian Federation",
    "Korea": "South Korea",
    "London": "United Kingdom",
    "Stockholm": "Sweden",
    "Buenos Aires": "Argentina",
    "Bali": "Indonesia",
    "Ile-de-France": "France",
    "Calenzana Haute-Corse / France": "France",
    "Baie de Somme/Montmartre": "France",
    "In between Paris and the French countryside (Normandy)": "France",
    "Turkey": "Turkey",
    "Saint-Barthelemy": "France",
    "Sint Maarten": "Netherlands",
    "Between Chi Chi Paris and La La land": "France",
    "Head of Innovation & Revenue": None,
    "(Indiquez au prealable le code postal)": "France",
    "Residence hôtelière http://www.rayz-suites.com/": "France",
    "Renseignez le code postal": "France",
    "on this planet": None,
    "Asia": None,
    "Londres et la Normandie :)": None,
}


def get_country(x):
    x = normalize_text(x)

    if x is None:
        return pd.NA

    if x in manual_locations:
        return manual_locations[x] or pd.NA

    try:
        country = pycountry.countries.lookup(x)
        return country.name
    except LookupError:
        return pd.NA


def extract_host_country(host_location):
    """Map free-text host_location to a country name; missing stays missing."""
    if pd.isna(host_location):
        return pd.NA
    text = str(host_location).strip()
    if not text:
        return pd.NA
    last = text.split(",")[-1].strip()
    return get_country(last)


def amenities_to_list(amenities):
    if pd.isna(amenities):
        return []
    items = str(amenities).strip("{}").split(",")
    cleaned = []
    for item in items:
        item = item.replace("[", "").replace("]", "").strip().strip("'").strip('"')
        if item:
            cleaned.append(item)
    return cleaned


def amenities_to_binary(df, amenities_column, amenities_mapping):
    df = df.copy()

    mapping = dict(
        zip(
            amenities_mapping["amenity"],
            amenities_mapping["category"],
        )
    )

    categories = amenities_mapping["category"].unique()

    for category in categories:
        if re.match(r"MULTIPLE:.+", str(category)):
            continue
        df[f"has_{category}"] = 0

    for idx, item in df[amenities_column].items():
        for amenity in amenities_to_list(item):
            category = mapping.get(amenity)
            if category is None:
                continue
            if re.match(r"MULTIPLE:.+", str(category)):
                category_list = str(category).split(" | ")
                category_list[0] = category_list[0].split(": ", 1)[1]
                for cat in category_list:
                    col = f"has_{cat}"
                    if col in df.columns:
                        df.at[idx, col] = 1
            else:
                col = f"has_{category}"
                if col in df.columns:
                    df.at[idx, col] = 1

    return df


# Negative lookbehind/lookahead only (atomic groups like (?>! ...) are invalid in Python).
amenity_groups = {
    "internet": r"\b(?:wi-?fi|internet|ethernet)\b",
    "tv_and_entertainment": (
        r"\b(?:tv|hdtv|netflix|roku|chromecast|amazon prime|disney|hbo|game|ping pong|"
        r"game console|piano|sound system|record player)\b"
    ),
    "kitchen_and_dining": (
        r"\b(?:kitchen(?:ette)?|refrigerator|fridge|freezer|microwave|baking|nespresso|bread|rice|barbecue|pasta|pizza|"
        r"oven|stove|dishwasher|coffee|kettle|toaster|blender|"
        r"cooking basics|dishes|silverware|wine glasses|dining table)\b|"
        r"\b(?:oven|stove)\b|"
        r"^\S+\s+(oven|stove)$"
    ),
    "climate_control": r"\b(?:air conditioning|heating|heater|fan|fireplace)\b",
    "laundry": r"\b(?:washer|(?<!hair )dryer|laundry|clothing(?! storage)|iron(?:ing)?)\b",
    "bathroom": r"\b(?:bath|(?<!outdoor )shower|hair dryer|shampoo|conditioner|soap|toilet|bidet|bathtub)\b",
    "bedroom_and_linens": (
        r"\b(?:bed linens?|linens?|pillow|blanket|extra pillows|closet|"
        r"wardrobe|clothing storage|hangers?)\b"
    ),
    "safety": (
        r"\b(?:smoke alarm|carbon monoxide|fire extinguisher|lock?|"
        r"first aid|security|safe|lockbox|locks?)\b"
    ),
    "parking_and_transport": r"\b(?:parking|garage|ev charger|electric vehicle|bicycles?|bikes?)\b",
    "outdoor": r"\b(?:patio|balcony|garden|backyard|terrace|bbq|grill|outdoor)\b",
    "pool_and_wellness": r"\b(?:pool(?!\s+table)|hot tub|jacuzzi|sauna|gym|fitness|spa)\b",
    "family": (
        r"\b(?:crib|cot|high chair|baby(?! bath)|children|child|changing table|babysitter)\b|"
        r"baby gate|baby monitor|baby bath|baby changing table|baby high chair|baby cot|Outlet covers|"
        r"\b(baby)\b"
    ),
    "workspace": r"\b(?:workspace|desk|office)\b",
    "accessibility": r"\b(?:wheelchair|accessible|step[- ]?free|wide doorway|elevator|lift)\b",
    "pets": r"\b(?:pets? allowed|pet[- ]?friendly)\b",
    "services": (
        r"\b(?:luggage dropoff|cleaning available|breakfast|"
        r"long term stays|host greets|doorman)\b"
    ),
    "hot_water": r"\b(?:hot water|hot water heater|hot water tank)\b",
    "essentials": r"\b(?:essentials)\b",
    "privacy": (
        r"\b(?:privacy|privacy screen|privacy curtains|privacy shield|private entrance|"
        r"window guards|Room-darkening shades)\b|"
        r"\b(private)\b"
    ),
    "confort_and_extra": (
        r"\b(?:confort|extra|pillow|blanket|extra pillows|hangers?)\b|"
        r"Lake access|Building staff|Cleaning products|mosquito net|Window AC unit|trash compactor|Portable fans|Keypad"
    ),
}


def categorize_amenity(amenity, groups=None):
    if groups is None:
        groups = amenity_groups
    if pd.isna(amenity):
        return "other"

    matches = [
        category
        for category, pattern in groups.items()
        if re.search(pattern, str(amenity), flags=re.IGNORECASE)
    ]

    if len(matches) == 0:
        return "other"
    if len(matches) == 1:
        return matches[0]
    return "MULTIPLE: " + " | ".join(matches)


ID_AND_TEXT_COLS = [
    "listing_id",
    "name",
    "host_id",
    "host_location",
    "amenities",
    "district",
    "city",
]

LEAKAGE_SCORE_COLS = [
    "review_scores_accuracy",
    "review_scores_cleanliness",
    "review_scores_checkin",
    "review_scores_communication",
    "review_scores_location",
    "review_scores_value",
]


def log_n(step, n):
    print(f"[{step}] n = {n:,}")


def add_missing_indicators(df, columns):
    df = df.copy()
    for col in columns:
        if col in df.columns:
            df[f"{col}_missing"] = df[col].isna().astype("int8")
    return df


def impute_numeric_from_train(X_train, X_val, X_test, columns):
    """Median impute using training statistics only."""
    X_train, X_val, X_test = X_train.copy(), X_val.copy(), X_test.copy()
    medians = {}
    for col in columns:
        if col not in X_train.columns:
            continue
        median = pd.to_numeric(X_train[col], errors="coerce").median()
        medians[col] = median
        for part in (X_train, X_val, X_test):
            part[col] = pd.to_numeric(part[col], errors="coerce").fillna(median)
    return X_train, X_val, X_test, medians
