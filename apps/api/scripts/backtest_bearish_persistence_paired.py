from pathlib import Path

import pandas as pd

INPUT = Path("data/backtests/trend_holdout_observations.csv")
OUTPUT = Path("data/backtests/bearish_persistence_paired.csv")

KEYS = ["symbol", "trading_date", "timestamp"]
EXPECTED_GAP = pd.Timedelta(minutes=60)


def main():
    df = pd.read_csv(INPUT)
    df["timestamp"] = pd.to_datetime(df["timestamp"])

    # One row per actual signal timestamp.
    signals = (
        df[df["horizon_minutes"] == 15]
        .sort_values(KEYS)
        .drop_duplicates(KEYS)
        .copy()
    )

    pairs = []

    for (symbol, trading_date), group in signals.groupby(
        ["symbol", "trading_date"]
    ):
        group = group.sort_values("timestamp").reset_index(drop=True)

        for i in range(1, len(group)):
            previous = group.iloc[i - 1]
            current = group.iloc[i]

            if (
                previous["direction"] == "BEARISH"
                and current["direction"] == "BEARISH"
                and current["timestamp"] - previous["timestamp"]
                == EXPECTED_GAP
            ):
                pairs.append({
                    "symbol": symbol,
                    "trading_date": trading_date,
                    "initial_timestamp": previous["timestamp"],
                    "confirmation_timestamp": current["timestamp"],
                })
                break

    pairs = pd.DataFrame(pairs)

    if pairs.empty:
        print("No matched bearish persistence pairs found.")
        return

    print("MATCHED STOCK-DAYS:", len(pairs))
    print("UNIQUE STOCKS:", pairs["symbol"].nunique())
    print("TRADING DATES:", pairs["trading_date"].nunique())

    results = []

    for horizon in [15, 30, 60]:
        source = df[df["horizon_minutes"] == horizon].copy()

        initial = pairs.merge(
            source[
                KEYS + ["bearish_directional_return_pct"]
            ],
            left_on=["symbol", "trading_date", "initial_timestamp"],
            right_on=KEYS,
            how="inner",
        )

        confirmation = pairs.merge(
            source[
                KEYS + ["bearish_directional_return_pct"]
            ],
            left_on=[
                "symbol",
                "trading_date",
                "confirmation_timestamp",
            ],
            right_on=KEYS,
            how="inner",
        )

        initial = initial.rename(columns={
            "bearish_directional_return_pct": "initial_return"
        })

        confirmation = confirmation.rename(columns={
            "bearish_directional_return_pct": "confirmation_return"
        })

        matched = initial[
            ["symbol", "trading_date", "initial_return"]
        ].merge(
            confirmation[
                ["symbol", "trading_date", "confirmation_return"]
            ],
            on=["symbol", "trading_date"],
            how="inner",
        )

        matched["difference"] = (
            matched["confirmation_return"]
            - matched["initial_return"]
        )

        daily = (
            matched.groupby("trading_date")
            .agg(
                stocks=("symbol", "count"),
                initial_mean=("initial_return", "mean"),
                confirmation_mean=("confirmation_return", "mean"),
                improvement=("difference", "mean"),
            )
        )

        print(f"\n{'=' * 65}")
        print(f"BEARISH — PAIRED COMPARISON: {horizon} MINUTES")
        print("=" * 65)
        print(daily.round(4).to_string())

        print("\nEQUAL-WEIGHT DATE RESULTS")
        print("Matched stock-days:", len(matched))
        print("Initial mean:", round(daily["initial_mean"].mean(), 4))
        print(
            "Confirmation mean:",
            round(daily["confirmation_mean"].mean(), 4),
        )
        print(
            "Improvement:",
            round(daily["improvement"].mean(), 4),
        )
        print(
            "Dates confirmation improved:",
            int((daily["improvement"] > 0).sum()),
            "/",
            len(daily),
        )

        matched["horizon_minutes"] = horizon
        results.append(matched)

    output = pd.concat(results, ignore_index=True)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(OUTPUT, index=False)
    print("\nSaved:", OUTPUT)


if __name__ == "__main__":
    main()
