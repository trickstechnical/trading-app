
from __future__ import annotations

from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[1]

INPUT_FILE = BASE_DIR / "data/backtests/expanded_trend_observations.csv"
OUTPUT_FILE = BASE_DIR / "data/backtests/individual_trend_conditions_summary.csv"

PERIODS = {
    "32_STOCK_PERIOD": ("2026-11-11", "2026-11-26"),
    "219_STOCK_PERIOD": ("2026-11-27", "2026-12-02"),
}

HORIZONS = [15, 30, 60]

CONDITIONS = {
    "BULLISH": {
        "ema_alignment": lambda df: df["ema20"] > df["ema50"],
        "price_above_fast_ema": lambda df: df["close"] > df["ema20"],
        "positive_momentum": lambda df: df["momentum_pct"] >= 0.0005,
        "sufficient_ema_separation": lambda df: df["ema_spread_atr"] >= 0.10,
    },
    "BEARISH": {
        "ema_alignment": lambda df: df["ema20"] < df["ema50"],
        "price_below_fast_ema": lambda df: df["close"] < df["ema20"],
        "negative_momentum": lambda df: df["momentum_pct"] <= -0.0005,
        "sufficient_ema_separation": lambda df: df["ema_spread_atr"] >= 0.10,
    },
}


def load_data() -> pd.DataFrame:
    df = pd.read_csv(INPUT_FILE)

    required = [
        "symbol",
        "trading_date",
        "timestamp",
        "horizon_minutes",
        "close",
        "ema20",
        "ema50",
        "momentum_pct",
        "ema_spread_atr",
        "bullish_conditions",
        "bearish_conditions",
        "bullish_directional_return_pct",
        "bearish_directional_return_pct",
    ]

    missing = set(required) - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")

    numeric_columns = [
        "horizon_minutes",
        "close",
        "ema20",
        "ema50",
        "momentum_pct",
        "ema_spread_atr",
        "bullish_conditions",
        "bearish_conditions",
        "bullish_directional_return_pct",
        "bearish_directional_return_pct",
    ]

    for column in numeric_columns:
        df[column] = pd.to_numeric(df[column], errors="coerce")

    df["trading_date"] = pd.to_datetime(
        df["trading_date"]
    ).dt.date

    return df


def assign_period(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["period"] = ""

    for name, (start, end) in PERIODS.items():
        start_date = pd.to_datetime(start).date()
        end_date = pd.to_datetime(end).date()

        mask = df["trading_date"].between(start_date, end_date)
        df.loc[mask, "period"] = name

    return df[df["period"] != ""].copy()


def build_condition_data(df: pd.DataFrame) -> pd.DataFrame:
    results = []

    for direction, conditions in CONDITIONS.items():
        return_column = (
            "bullish_directional_return_pct"
            if direction == "BULLISH"
            else "bearish_directional_return_pct"
        )

        for condition_name, condition_function in conditions.items():
            part = df[
                [
                    "period",
                    "symbol",
                    "trading_date",
                    "timestamp",
                    "horizon_minutes",
                    return_column,
                ]
            ].copy()

            part["direction"] = direction
            part["condition"] = condition_name
            part["condition_true"] = condition_function(df).values
            part["directional_return_pct"] = part[return_column]

            part = part.drop(
                columns=[return_column]
            )

            results.append(part)

    return pd.concat(results, ignore_index=True)


def calculate_metrics(group: pd.DataFrame) -> dict:
    returns = group["directional_return_pct"]

    daily = (
        group.groupby("trading_date")["directional_return_pct"]
        .agg(
            daily_return="mean",
            daily_win_rate=lambda values: (values > 0).mean() * 100,
        )
    )

    stock = (
        group.groupby("symbol")["directional_return_pct"]
        .agg(
            stock_return="mean",
            stock_win_rate=lambda values: (values > 0).mean() * 100,
        )
    )

    return {
        "samples": len(group),
        "symbols": group["symbol"].nunique(),
        "dates": group["trading_date"].nunique(),
        "win_rate_pct": (returns > 0).mean() * 100,
        "average_return_pct": returns.mean(),
        "median_return_pct": returns.median(),
        "equal_date_return_pct": daily["daily_return"].mean(),
        "equal_date_win_rate_pct": daily["daily_win_rate"].mean(),
        "equal_stock_return_pct": stock["stock_return"].mean(),
        "equal_stock_win_rate_pct": stock["stock_win_rate"].mean(),
    }


def main() -> None:
    df = load_data()
    df = assign_period(df)

    # Verify that reconstructed conditions match production score counts.
    bullish_count = sum(
        condition(df).astype(int)
        for condition in CONDITIONS["BULLISH"].values()
    )

    bearish_count = sum(
        condition(df).astype(int)
        for condition in CONDITIONS["BEARISH"].values()
    )

    bullish_mismatches = (
        bullish_count != df["bullish_conditions"]
    ).sum()

    bearish_mismatches = (
        bearish_count != df["bearish_conditions"]
    ).sum()

    print("CONDITION RECONSTRUCTION CHECK")
    print(f"Bullish score mismatches: {bullish_mismatches}")
    print(f"Bearish score mismatches: {bearish_mismatches}")

    if bullish_mismatches or bearish_mismatches:
        raise ValueError(
            "Reconstructed conditions do not match historical scores."
        )

    data = build_condition_data(df)
    data = data[data["horizon_minutes"].isin(HORIZONS)]

    rows = []

    group_columns = [
        "period",
        "direction",
        "condition",
        "condition_true",
        "horizon_minutes",
    ]

    for keys, group in data.groupby(group_columns):
        period, direction, condition, condition_true, horizon = keys

        rows.append({
            "period": period,
            "direction": direction,
            "condition": condition,
            "condition_state": "TRUE" if condition_true else "FALSE",
            "horizon_minutes": int(horizon),
            **calculate_metrics(group),
        })

    summary = pd.DataFrame(rows).sort_values(
        [
            "period",
            "direction",
            "condition",
            "horizon_minutes",
            "condition_state",
        ]
    )

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(OUTPUT_FILE, index=False)

    display_columns = [
        "period",
        "direction",
        "condition",
        "condition_state",
        "horizon_minutes",
        "samples",
        "symbols",
        "dates",
        "win_rate_pct",
        "average_return_pct",
        "equal_date_return_pct",
        "equal_stock_return_pct",
    ]

    print("\nINDIVIDUAL TREND CONDITION VALIDATION")
    print("=" * 120)

    print(
        summary[display_columns].to_string(
            index=False,
            formatters={
                column: lambda value: f"{value:.4f}"
                for column in [
                    "win_rate_pct",
                    "average_return_pct",
                    "equal_date_return_pct",
                    "equal_stock_return_pct",
                ]
            },
        )
    )

    print(f"\nSaved: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
