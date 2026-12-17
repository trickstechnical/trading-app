
from pathlib import Path

import numpy as np
import pandas as pd


INPUT = Path("data/backtests/expanded_trend_observations.csv")
OUTPUT = Path("data/backtests/market_regime_summary.csv")

PRIMARY_DATES = [
    "2026-11-27",
    "2026-11-30",
    "2026-12-01",
    "2026-12-02",
]

NIFTY_SYMBOL = "NSE:NIFTY50-INDEX"


def main():
    df = pd.read_csv(INPUT)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df["trading_date"] = df["trading_date"].astype(str)

    # Build one contemporaneous market-regime row per timestamp.
    nifty = df[
        (df["symbol"] == NIFTY_SYMBOL)
        & df["trading_date"].isin(PRIMARY_DATES)
    ][
        ["timestamp", "trading_date", "direction",
         "bullish_score", "bearish_score"]
    ].copy()

    consistency = nifty.groupby("timestamp")["direction"].nunique()
    if (consistency > 1).any():
        raise ValueError("Conflicting NIFTY regimes at identical timestamps.")

    nifty = nifty.drop_duplicates("timestamp").rename(
        columns={"direction": "market_regime"}
    )

    # Only actual stock signals, not neutral stock observations.
    stocks = df[
        (~df["symbol"].eq(NIFTY_SYMBOL))
        & df["trading_date"].isin(PRIMARY_DATES)
        & df["direction"].isin(["BULLISH", "BEARISH"])
    ].copy()

    merged = stocks.merge(
        nifty[["timestamp", "market_regime"]],
        on="timestamp",
        how="left",
        validate="many_to_one",
        indicator=True,
    )

    unmatched = merged["_merge"].ne("both").sum()
    if unmatched:
        raise ValueError(f"{unmatched} stock observations have no NIFTY match.")

    merged = merged.drop(columns="_merge")

    # Select the return aligned with the stock signal direction.
    merged["directional_return_pct"] = np.where(
        merged["direction"].eq("BULLISH"),
        merged["bullish_directional_return_pct"],
        merged["bearish_directional_return_pct"],
    )

    merged = merged.dropna(subset=["directional_return_pct"])

    # Pooled statistics.
    pooled = (
        merged.groupby(
            ["market_regime", "direction", "horizon_minutes"]
        )
        .agg(
            sample_count=("directional_return_pct", "size"),
            positive_return_count=(
                "directional_return_pct",
                lambda x: (x > 0).sum(),
            ),
            win_rate_pct=(
                "directional_return_pct",
                lambda x: (x > 0).mean() * 100,
            ),
            average_return_pct=("directional_return_pct", "mean"),
            median_return_pct=("directional_return_pct", "median"),
        )
        .reset_index()
    )

    # Equal-date: average signals within each date, then average dates.
    daily = (
        merged.groupby(
            [
                "market_regime",
                "direction",
                "horizon_minutes",
                "trading_date",
            ]
        )["directional_return_pct"]
        .mean()
        .reset_index()
    )

    equal_date = (
        daily.groupby(
            ["market_regime", "direction", "horizon_minutes"]
        )
        .agg(
            dates=("trading_date", "nunique"),
            equal_date_return_pct=("directional_return_pct", "mean"),
            positive_dates=(
                "directional_return_pct",
                lambda x: (x > 0).sum(),
            ),
        )
        .reset_index()
    )

    # Equal-stock: average each stock's observations per date first.
    stock_daily = (
        merged.groupby(
            [
                "market_regime",
                "direction",
                "horizon_minutes",
                "trading_date",
                "symbol",
            ]
        )["directional_return_pct"]
        .mean()
        .reset_index()
    )

    equal_stock = (
        stock_daily.groupby(
            ["market_regime", "direction", "horizon_minutes"]
        )["directional_return_pct"]
        .mean()
        .reset_index(name="equal_stock_return_pct")
    )

    summary = (
        pooled.merge(
            equal_date,
            on=["market_regime", "direction", "horizon_minutes"],
        )
        .merge(
            equal_stock,
            on=["market_regime", "direction", "horizon_minutes"],
        )
        .sort_values(
            ["direction", "horizon_minutes", "market_regime"]
        )
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(OUTPUT, index=False)

    print("EXPERIMENT COVERAGE")
    print("Stock observations:", len(merged))
    print("Matched NIFTY timestamps:", merged["timestamp"].nunique())
    print("Trading dates:", merged["trading_date"].nunique())

    print("\nNIFTY REGIME OBSERVATIONS")
    print(
        nifty.groupby("market_regime")
        .agg(
            timestamps=("timestamp", "nunique"),
            dates=("trading_date", "nunique"),
        )
        .to_string()
    )

    print("\nSTOCK SIGNALS BY MARKET REGIME")
    print(
        merged.groupby(["market_regime", "direction"])
        .size()
        .unstack(fill_value=0)
        .to_string()
    )

    print("\nRESULTS")
    display_columns = [
        "market_regime",
        "direction",
        "horizon_minutes",
        "sample_count",
        "win_rate_pct",
        "average_return_pct",
        "equal_date_return_pct",
        "positive_dates",
        "dates",
        "equal_stock_return_pct",
    ]

    print(
        summary[display_columns]
        .round(4)
        .to_string(index=False)
    )

    print(f"\nSaved: {OUTPUT}")


if __name__ == "__main__":
    main()
