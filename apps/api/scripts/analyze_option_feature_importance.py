
from pathlib import Path

import joblib
import pandas as pd
from sklearn.inspection import permutation_importance

from train_option_baseline import (
    FEATURES,
    VALIDATION_FILE,
    load_dataset,
)


BASE_DIR = Path(__file__).resolve().parents[1]
MODEL_PATH = (
    BASE_DIR
    / "data"
    / "ml"
    / "models"
    / "options_baseline_hgb.joblib"
)

OUTPUT_PATH = (
    BASE_DIR
    / "data"
    / "ml"
    / "option_feature_importance.csv"
)


def main():
    print("Loading trained model...")

    model = joblib.load(MODEL_PATH)

    print("Loading validation dataset...")

    X_validation, y_validation = load_dataset(VALIDATION_FILE)

    print("Calculating permutation importance...")

    result = permutation_importance(
        model,
        X_validation,
        y_validation,
        scoring="roc_auc",
        n_repeats=10,
        random_state=42,
        n_jobs=-1,
    )

    importance = pd.DataFrame({
        "feature": FEATURES,
        "importance_mean": result.importances_mean,
        "importance_std": result.importances_std,
    })

    importance = importance.sort_values(
        "importance_mean",
        ascending=False,
    ).reset_index(drop=True)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    importance.to_csv(OUTPUT_PATH, index=False)

    print("\nFEATURE IMPORTANCE")
    print("=" * 65)

    for _, row in importance.iterrows():
        print(
            f"{row['feature']:<25}"
            f" Mean: {row['importance_mean']:>9.5f}"
            f"  Std: {row['importance_std']:>9.5f}"
        )

    print(f"\nSaved: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
