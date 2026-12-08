from pathlib import Path

import joblib
import pandas as pd

BASE_DIR = Path(__file__).resolve().parents[1]
ML_DIR = BASE_DIR / "data" / "ml" / "expanded_20261207"
MODEL_DIR = ML_DIR / "models"

MODEL_PATH = MODEL_DIR / "options_reduced_hgb.joblib"
VALIDATION_FILE = ML_DIR / "options_validation.csv"
TEST_FILE = ML_DIR / "options_test.csv"

OUTPUT_FILE = ML_DIR / "options_test_simulation.csv"
TRADES_FILE = ML_DIR / "options_test_trades.csv"

THRESHOLDS = [0.55]
COSTS_R = [0.00, 0.05, 0.10, 0.15]


def load_data():
    print("Loading model and test dataset...")

    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Model not found: {MODEL_PATH}")

    if not TEST_FILE.exists():
        raise FileNotFoundError(f"Test dataset not found: {TEST_FILE}")

    saved = joblib.load(MODEL_PATH)
    model = saved["model"]
    features = saved["features"]

    df = pd.read_csv(TEST_FILE)

    required = set(
        features
        + [
            "timestamp",
            "outcome_timestamp",
            "underlying_symbol",
            "option_symbol",
            "option_contract_id",
            "label",
        ]
    )

    missing = required - set(df.columns)

    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    X = df[features].copy()

    for column in features:
        X[column] = pd.to_numeric(
            X[column],
            errors="coerce",
        )

    df["label"] = pd.to_numeric(
        df["label"],
        errors="coerce",
    )

    df["timestamp"] = pd.to_datetime(
        df["timestamp"],
        utc=True,
        errors="coerce",
    )

    df["outcome_timestamp"] = pd.to_datetime(
        df["outcome_timestamp"],
        utc=True,
        errors="coerce",
    )

    valid_rows = (
        df["label"].isin([0, 1])
        & df["timestamp"].notna()
        & df["outcome_timestamp"].notna()
        & df["underlying_symbol"].notna()
        & df["option_symbol"].notna()
        & df["outcome_timestamp"].gt(df["timestamp"])
    )

    df = df.loc[valid_rows].copy()
    X = X.loc[valid_rows]

    if df.empty:
        raise ValueError("No valid validation rows available.")

    df["label"] = df["label"].astype(int)
    df["probability"] = model.predict_proba(X)[:, 1]

    print(f"Test rows: {len(df)}")
    print(
        "Unique underlyings:",
        df["underlying_symbol"].nunique(),
    )

    return df


def simulate(df, threshold):
    candidates = df[df["probability"] >= threshold].copy()

    candidates = candidates.sort_values(
        [
            "underlying_symbol",
            "timestamp",
            "probability",
        ],
        ascending=[True, True, False],
    )

    selected_trades = []

    for underlying, group in candidates.groupby("underlying_symbol"):
        active_until = None

        for timestamp, simultaneous in group.groupby(
            "timestamp",
            sort=True,
        ):
            # Do not allow a new trade at or before the
            # previous trade's outcome timestamp.
            if active_until is not None and timestamp <= active_until:
                continue

            # One contract per underlying at each timestamp:
            # choose the highest-confidence candidate.
            trade = simultaneous.sort_values(
                "probability",
                ascending=False,
            ).iloc[0]

            outcome_timestamp = trade["outcome_timestamp"]
            label = int(trade["label"])

            gross_r = 2.0 if label == 1 else -1.0

            selected_trades.append(
                {
                    "threshold": threshold,
                    "underlying_symbol": underlying,
                    "option_symbol": trade["option_symbol"],
                    "option_contract_id": trade["option_contract_id"],
                    "timestamp": timestamp,
                    "outcome_timestamp": outcome_timestamp,
                    "probability": trade["probability"],
                    "label": label,
                    "gross_r": gross_r,
                }
            )

            active_until = outcome_timestamp

    return pd.DataFrame(selected_trades)


def build_summary(trades, threshold):
    if trades.empty:
        return None

    wins = int((trades["label"] == 1).sum())
    losses = int((trades["label"] == 0).sum())
    total = len(trades)

    gross_total_r = trades["gross_r"].sum()

    result = {
        "threshold": threshold,
        "trades": total,
        "wins": wins,
        "losses": losses,
        "win_rate_pct": wins / total * 100,
        "gross_expectancy_r": trades["gross_r"].mean(),
        "total_gross_r": gross_total_r,
        "underlyings": trades["underlying_symbol"].nunique(),
    }

    for cost in COSTS_R:
        net_r = trades["gross_r"] - cost

        result[f"net_expectancy_{cost:.2f}r"] = net_r.mean()
        result[f"net_total_{cost:.2f}r"] = net_r.sum()

    return result


def main():
    df = load_data()

    all_trades = []
    summary = []

    for threshold in THRESHOLDS:
        print(f"\nSimulating threshold: {threshold:.2f}")

        trades = simulate(df, threshold)

        if trades.empty:
            print("No trades selected.")
            continue

        all_trades.append(trades)

        result = build_summary(trades, threshold)

        if result:
            summary.append(result)

    if not summary:
        raise ValueError("No trades generated at any threshold.")

    summary_df = pd.DataFrame(summary)

    print("\nNON-OVERLAPPING TRADE SIMULATION")
    print("=" * 130)

    print(
        summary_df.to_string(
            index=False,
            formatters={
                "win_rate_pct": "{:.2f}%".format,
                "gross_expectancy_r": "{:.4f}".format,
                "total_gross_r": "{:.2f}".format,
            },
        )
    )

    trades_df = pd.concat(
        all_trades,
        ignore_index=True,
    )

    summary_df.to_csv(OUTPUT_FILE, index=False)
    trades_df.to_csv(TRADES_FILE, index=False)

    print("\nSummary saved:", OUTPUT_FILE)
    print("Detailed trades saved:", TRADES_FILE)


if __name__ == "__main__":
    main()
