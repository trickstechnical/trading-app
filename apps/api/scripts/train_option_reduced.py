
from pathlib import Path

import joblib
import pandas as pd

from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    balanced_accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score,
    average_precision_score,
    confusion_matrix,
)
from sklearn.utils.class_weight import compute_sample_weight


BASE_DIR = Path(__file__).resolve().parents[1]
ML_DIR = BASE_DIR / "data" / "ml" / "expanded_20261207"

TRAIN_FILE = ML_DIR / "options_train.csv"
VALIDATION_FILE = ML_DIR / "options_validation.csv"

MODEL_DIR = ML_DIR / "models"

FEATURES = [
    "average_volume_20",
    "atr_14",
    "volume",
    "candle_body",
    "macd",
    "rsi_14",
    "candle_range_pct",
]


def load_dataset(path):
    df = pd.read_csv(path)

    X = df[FEATURES].copy()

    for column in FEATURES:
        X[column] = pd.to_numeric(
            X[column],
            errors="coerce",
        )

    y = df["label"].astype(int)

    return X, y


def evaluate(name, model, X, y):
    predictions = model.predict(X)
    probabilities = model.predict_proba(X)[:, 1]

    print(f"\n{name}")
    print("=" * 50)

    print(
        "Balanced accuracy:",
        round(balanced_accuracy_score(y, predictions), 4),
    )
    print(
        "Precision:",
        round(precision_score(y, predictions, zero_division=0), 4),
    )
    print(
        "Recall:",
        round(recall_score(y, predictions, zero_division=0), 4),
    )
    print(
        "F1:",
        round(f1_score(y, predictions, zero_division=0), 4),
    )
    print(
        "ROC-AUC:",
        round(roc_auc_score(y, probabilities), 4),
    )
    print(
        "Average precision:",
        round(average_precision_score(y, probabilities), 4),
    )

    print("Confusion matrix:")
    print(confusion_matrix(y, predictions, labels=[0, 1]))


def main():
    print("Loading datasets...")

    X_train, y_train = load_dataset(TRAIN_FILE)
    X_validation, y_validation = load_dataset(VALIDATION_FILE)

    print("Training rows:", len(X_train))
    print("Validation rows:", len(X_validation))
    print("Features:", len(FEATURES))

    model = HistGradientBoostingClassifier(
        max_iter=100,
        learning_rate=0.1,
        max_leaf_nodes=15,
        l2_regularization=1.0,
        random_state=42,
    )

    weights = compute_sample_weight(
        class_weight="balanced",
        y=y_train,
    )

    print("\nTraining reduced-feature model...")

    model.fit(
        X_train,
        y_train,
        sample_weight=weights,
    )

    evaluate(
        "TRAINING RESULTS",
        model,
        X_train,
        y_train,
    )

    evaluate(
        "VALIDATION RESULTS",
        model,
        X_validation,
        y_validation,
    )

    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    model_path = MODEL_DIR / "options_reduced_hgb.joblib"

    joblib.dump(
        {
            "model": model,
            "features": FEATURES,
        },
        model_path,
    )

    print("\nModel saved:", model_path)


if __name__ == "__main__":
    main()
