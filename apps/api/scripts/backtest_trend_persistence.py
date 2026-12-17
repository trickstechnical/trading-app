from pathlib import Path

import pandas as pd


INPUT = Path("data/backtests/trend_holdout_observations.csv")
OUTPUT = Path("data/backtests/trend_persistence_results.csv")

EXPECTED_GAP = pd.Timedelta(minutes=60)
PERSISTENCE_LEVELS = [1, 2, 3, 4]
HORIZONS = [15, 30, 60]

DIRECTIONS = {
    "BEARISH": "bearish_directional_return_pct",
    "BULLISH": "bullish_directional_return_pct",
}

KEYS = ["symbol", "trading_date", "timestamp"]


def load_data():
    df = pd.read_csv(INPUT)

    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df["trading_date"] = df["trading_date"].astype(str)

    # One signal observation per stock/date/timestamp.
    # The original CSV repeats each observation for each horizon.
    base = (
        df.sort_values(KEYS + ["horizon_minutes"])
        .drop_duplicates(KEYS)
        .sort_values(KEYS)
        .reset_index(drop=True)
    )

    return df, base


def build_events(base):
    events = []

    for (symbol, trading_date), group in base.groupby(
        ["symbol", "trading_date"],
        sort=False,
    ):
        group = group.sort_values("timestamp")

        previous_timestamp = None
        previous_direction = None
        streak = 0

        for _, row in group.iterrows():
            timestamp = row["timestamp"]
            direction = row["direction"]

            consecutive = (
                previous_timestamp is not None
                and timestamp - previous_timestamp == EXPECTED_GAP
            )

            if not consecutive:
                streak = 0
                previous_direction = None

            if direction in DIRECTIONS:
                if direction == previous_direction:
                    streak += 1
                else:
                    streak = 1

                # Record only the first observation reaching each level.
                if streak in PERSISTENCE_LEVELS:
                    events.append({
                        "symbol": symbol,
                        "trading_date": trading_date,
                        "timestamp": timestamp,
                        "direction": direction,
                        "persistence": streak,
                    })
            else:
                streak = 0

            previous_timestamp = timestamp
            previous_direction = (
                direction if direction in DIRECTIONS else None
            )

    return pd.DataFrame(events)


def summarize(events, original):
    results = []

    for direction, return_column in DIRECTIONS.items():
        direction_events = events[
            events["direction"] == direction
        ].copy()

        for horizon in HORIZONS:
            source = original[
                (original["direction"] == direction)
                & (original["horizon_minutes"] == horizon)
            ][KEYS + [return_column]].drop_duplicates(KEYS)

            for persistence in PERSISTENCE_LEVELS:
                subset = direction_events[
                    direction_events["persistence"] == persistence
                ]

                merged = subset.merge(
                    source,
                    on=KEYS,
                    how="inner",
                ).dropna(subset=[return_column])

                if merged.empty:
                    continue

                # Equal weight each stock within a trading date.
                stock_day = (
                    merged.groupby(["trading_date", "symbol"])[return_column]
                    .mean()
                    .reset_index(name="stock_day_return")
                )

                daily = (
                    stock_day.groupby("trading_date")
                    .agg(
                        stocks=("symbol", "count"),
                        equal_stock_mean=("stock_day_return", "mean"),
                        median_stock_mean=("stock_day_return", "median"),
                    )
                )

                results.append({
                    "direction": direction,
                    "persistence": persistence,
                    "horizon_minutes": horizon,
                    "samples": len(merged),
                    "symbols": merged["symbol"].nunique(),
                    "stock_days": len(stock_day),
                    "trading_dates": merged["trading_date"].nunique(),
                    "win_rate_pct": (
                        merged[return_column] > 0
                    ).mean() * 100,
                    "mean_return_pct": merged[return_column].mean(),
                    "median_return_pct": merged[return_column].median(),
                    "equal_date_mean_pct": (
                        daily["equal_stock_mean"].mean()
                    ),
                    "positive_dates": int(
                        (daily["equal_stock_mean"] > 0).sum()
                    ),
                })

    return pd.DataFrame(results)


def main():
    original, base = load_data()

    print("\nINPUT")
    print("Original rows:", len(original))
    print("Unique signal observations:", len(base))
    print("Symbols:", base["symbol"].nunique())
    print("Trading dates:", base["trading_date"].nunique())

    print("\nHORIZON ROWS PER SIGNAL TIMESTAMP")
    print(
        original.groupby(KEYS)["horizon_minutes"]
        .nunique()
        .value_counts()
        .sort_index()
        .to_string()
    )

    print("\nUNIQUE OBSERVATION TIMESTAMP GAPS")
    gaps = (
        base.groupby(["symbol", "trading_date"])["timestamp"]
        .diff()
        .dropna()
        .value_counts()
    )
    print(gaps.head(15).to_string())

    print("\nUNIQUE OBSERVATIONS BY DIRECTION")
    print(base["direction"].value_counts().to_string())

    events = build_events(base)

    if events.empty:
        print("\nNo persistence events found.")
        return

    print("\nPERSISTENCE EVENT COUNTS")
    print(
        events.groupby(["direction", "persistence"])
        .size()
        .to_string()
    )

    results = summarize(events, original)

    print("\nPERSISTENCE PERFORMANCE")
    print(results.round(4).to_string(index=False))

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(OUTPUT, index=False)

    print("\nSaved:", OUTPUT)


if __name__ == "__main__":
    main()
