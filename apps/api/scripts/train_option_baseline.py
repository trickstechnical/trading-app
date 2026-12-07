
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.utils.class_weight import compute_sample_weight


BASE_DIR = Path(__file__).resolve().parents[1]
ML_DIR = BASE_DIR / "data" / "ml" / "expanded_20261207"
MODEL_DIR = ML_DIR / "models"

TRAIN_FILE = ML_DIR / "options_train.csv"
VALIDATION_FILE = ML_DIR / "options_validation.csv"

FEATURES = [
    "open",
    "high",
    "low",
    "close",
    "volume",
    "return_1",
    "candle_body",
    "candle_range",
    "candle_range_pct",
    "ema_9",
    "ema_20",
    "ema_50",
    "rsi_14",
    "macd",
    "macd_signal",
    "macd_histogram",
    "atr_14",
    "volatility_20",
    "average_volume_20",
    "relative_volume",
    "is_zero_volume",
    "is_flat_candle",
]

TARGET = "label"


def load_dataset(path):
    df = pd.read_csv(path)

    missing = set(FEATURES + [TARGET]) - set(df.columns)
    if missing:
        raise ValueError(
            f"Missing columns in {path.name}: {sorted(missing)}"
        )

    X = df[FEATURES].copy()

    for column in FEATURES:
        if column in ("is_zero_volume", "is_flat_candle"):
            X[column] = (
                X[column]
                .astype("string")
                .str.lower()
                .map({"true": 1, "false": 0})
            )
        else:
            X[column] = pd.to_numeric(
                X[column],
                errors="coerce",
            )

    y = pd.to_numeric(
        df[TARGET],
        errors="raise",
    ).astype(int)

    if not y.isin([0, 1]).all():
        raise ValueError(
            f"Invalid labels found in {path.name}"
        )

    return X, y


def evaluate_model(name, model, X, y):
    predictions = model.predict(X)
    probabilities = model.predict_proba(X)[:, 1]

    print(f"\n{name}")
    print("-" * 50)
    print(f"Rows: {len(y)}")
    print(
        f"Accuracy:          "
        f"{accuracy_score(y, predictions):.4f}"
    )
    print(
        f"Balanced accuracy: "
        f"{balanced_accuracy_score(y, predictions):.4f}"
    )
    print(
        f"Precision:         "
        f"{precision_score(y, predictions, zero_division=0):.4f}"
    )
    print(
        f"Recall:            "
        f"{recall_score(y, predictions, zero_division=0):.4f}"
    )
    print(
        f"F1:                "
        f"{f1_score(y, predictions, zero_division=0):.4f}"
    )

    if y.nunique() == 2:
        print(
            f"ROC-AUC:           "
            f"{roc_auc_score(y, probabilities):.4f}"
        )
        print(
            f"Average precision: "
            f"{average_precision_score(y, probabilities):.4f}"
        )

    print("Confusion matrix [stop, target]:")
    print(confusion_matrix(y, predictions, labels=[0, 1]))


def main():
    print("Loading datasets...")

    X_train, y_train = load_dataset(TRAIN_FILE)
    X_validation, y_validation = load_dataset(VALIDATION_FILE)

    print(f"Training rows:   {len(X_train)}")
    print(f"Validation rows: {len(X_validation)}")
    print(f"Features:        {len(FEATURES)}")

    print("\nTraining label distribution:")
    print(y_train.value_counts().sort_index())

    print("\nValidation label distribution:")
    print(y_validation.value_counts().sort_index())

    model = HistGradientBoostingClassifier(
        max_iter=100,
        learning_rate=0.1,
        max_leaf_nodes=15,
        l2_regularization=1.0,
        random_state=42,
    )

    sample_weights = compute_sample_weight(
        class_weight="balanced",
        y=y_train,
    )

    print("\nTraining baseline model...")

    model.fit(
        X_train,
        y_train,
        sample_weight=sample_weights,
    )

    evaluate_model(
        "TRAINING RESULTS",
        model,
        X_train,
        y_train,
    )

    evaluate_model(
        "VALIDATION RESULTS",
        model,
        X_validation,
        y_validation,
    )

    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    model_path = MODEL_DIR / "options_baseline_hgb.joblib"
    joblib.dump(model, model_path)

    print(f"\nModel saved: {model_path}")


if __name__ == "__main__":
    main()
