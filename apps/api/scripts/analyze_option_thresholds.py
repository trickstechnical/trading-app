from pathlib import Path

import joblib
import pandas as pd
from sklearn.metrics import (
    balanced_accuracy_score,
    f1_score,
    precision_score,
    recall_score,
)

BASE_DIR = Path(__file__).resolve().parents[1]
ML_DIR = BASE_DIR / "data" / "ml" / "expanded_20261207"
MODEL_DIR = ML_DIR / "models"

MODEL_PATH = MODEL_DIR / "options_reduced_hgb.joblib"
VALIDATION_FILE = ML_DIR / "options_validation.csv"

OUTPUT_FILE = ML_DIR / "options_threshold_analysis.csv"

THRESHOLDS = [
    0.35,
    0.40,
    0.45,
    0.50,
    0.55,
    0.60,
    0.65,
    0.70,
    0.75,
    0.80,
]


def main():
    print("Loading model and validation data...")

    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Model not found: {MODEL_PATH}")

    if not VALIDATION_FILE.exists():
        raise FileNotFoundError(f"Validation dataset not found: {VALIDATION_FILE}")

    saved = joblib.load(MODEL_PATH)
    model = saved["model"]
    features = saved["features"]

    df = pd.read_csv(VALIDATION_FILE)

    missing = set(features + ["label"]) - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    X = df[features].copy()

    for column in features:
        X[column] = pd.to_numeric(X[column], errors="coerce")

    y = pd.to_numeric(df["label"], errors="raise").astype(int)

    if not y.isin([0, 1]).all():
        raise ValueError("Labels must contain only 0 and 1.")

    probabilities = model.predict_proba(X)[:, 1]

    print(f"Validation rows: {len(df)}")
    print(f"Features: {len(features)}")
    print(f"Positive label rate: {y.mean():.4f}")

    results = []

    for threshold in THRESHOLDS:
        predictions = (probabilities >= threshold).astype(int)

        trades = int(predictions.sum())

        if trades == 0:
            continue

        precision = precision_score(
            y,
            predictions,
            zero_division=0,
        )

        recall = recall_score(
            y,
            predictions,
            zero_division=0,
        )

        # Labels represent:
        # Target hit = +2R
        # Stop hit = -1R
        #
        # This is gross expectancy before trading costs.
        gross_expectancy = (precision * 2) - ((1 - precision) * 1)

        results.append(
            {
                "threshold": threshold,
                "signals": trades,
                "coverage_pct": trades / len(y) * 100,
                "precision": precision,
                "recall": recall,
                "f1": f1_score(
                    y,
                    predictions,
                    zero_division=0,
                ),
                "balanced_accuracy": balanced_accuracy_score(
                    y,
                    predictions,
                ),
                "gross_expectancy_R": gross_expectancy,
                "gross_total_R": trades * gross_expectancy,
            }
        )

    result_df = pd.DataFrame(results)

    if result_df.empty:
        raise ValueError("No predictions were generated.")

    print("\nTHRESHOLD ANALYSIS")
    print("=" * 125)

    print(
        result_df.to_string(
            index=False,
            formatters={
                "threshold": "{:.2f}".format,
                "coverage_pct": "{:.2f}%".format,
                "precision": "{:.4f}".format,
                "recall": "{:.4f}".format,
                "f1": "{:.4f}".format,
                "balanced_accuracy": "{:.4f}".format,
                "gross_expectancy_R": "{:.4f}".format,
                "gross_total_R": "{:.2f}".format,
            },
        )
    )

    result_df.to_csv(OUTPUT_FILE, index=False)

    print("\nSaved:", OUTPUT_FILE)


if __name__ == "__main__":
    main()
