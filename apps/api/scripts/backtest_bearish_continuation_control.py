from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[1]
INPUT_FILE = BASE_DIR / "data/backtests/trend_holdout_observations.csv"
OUTPUT_FILE = BASE_DIR / "data/backtests/bearish_continuation_control.csv"

HORIZONS = [15, 30, 60]
EXPECTED_GAP = pd.Timedelta(minutes=60)


def main() -> None:
    df = pd.read_csv(INPUT_FILE)

    required = {
        "symbol",
        "trading_date",
        "timestamp",
        "direction",
        "horizon_minutes",
        "bearish_directional_return_pct",
    }
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")

    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df["trading_date"] = df["trading_date"].astype(str)
    df["horizon_minutes"] = pd.to_numeric(
        df["horizon_minutes"], errors="coerce"
    )

    # One row per actual signal observation. The 15m row exists for
    # every signal timestamp in this dataset.
    observations = (
        df.loc[df["horizon_minutes"] == 15]
        .sort_values(["symbol", "trading_date", "timestamp"])
        .drop_duplicates(["symbol", "trading_date", "timestamp"])
        .copy()
    )

    events = []

    for (symbol, trading_date), group in observations.groupby(
        ["symbol", "trading_date"], sort=False
    ):
        group = group.sort_values("timestamp").reset_index(drop=True)

        # Keep only the first bearish observation with an immediately
        # following hourly observation.
        for index, row in group.iterrows():
            if row["direction"] != "BEARISH":
                continue

            next_index = index + 1
            if next_index >= len(group):
                continue

            next_row = group.iloc[next_index]
            actual_gap = next_row["timestamp"] - row["timestamp"]

            # Do not treat missing hourly observations as continuation
            # or discontinuation.
            if actual_gap != EXPECTED_GAP:
                continue

            next_direction = next_row["direction"]
            group_name = (
                "CONTINUED_BEARISH"
                if next_direction == "BEARISH"
                else "BROKE_BEARISH"
            )

            events.append(
                {
                    "symbol": symbol,
                    "trading_date": trading_date,
                    "initial_timestamp": row["timestamp"],
                    "next_timestamp": next_row["timestamp"],
                    "next_direction": next_direction,
                    "group": group_name,
                }
            )
            break

    event_df = pd.DataFrame(events)

    if event_df.empty:
        raise RuntimeError(
            "No eligible events found. Check timestamps and directions."
        )

    print("\nELIGIBLE INITIAL BEARISH EVENTS")
    print(f"Total: {len(event_df)}")
    print(f"Symbols: {event_df['symbol'].nunique()}")
    print(f"Trading dates: {event_df['trading_date'].nunique()}")
    print("\nGROUP COUNTS")
    print(event_df["group"].value_counts().to_string())

    # Attach outcomes from the initial timestamp, not the confirmation
    # timestamp. This keeps both groups time-matched.
    outcomes = df[
        [
            "symbol",
            "trading_date",
            "timestamp",
            "horizon_minutes",
            "bearish_directional_return_pct",
        ]
    ].rename(
        columns={
            "timestamp": "initial_timestamp",
            "bearish_directional_return_pct": "return_pct",
        }
    )

    results = event_df.merge(
        outcomes,
        on=["symbol", "trading_date", "initial_timestamp"],
        how="left",
        validate="one_to_many",
    )

    results = results[
        results["horizon_minutes"].isin(HORIZONS)
        & results["return_pct"].notna()
    ].copy()

    results.to_csv(OUTPUT_FILE, index=False)
    print(f"\nSaved detailed results: {OUTPUT_FILE}")

    for horizon in HORIZONS:
        subset = results[results["horizon_minutes"] == horizon].copy()
        if subset.empty:
            continue

        print(f"\n{'=' * 65}")
        print(f"BEARISH DIRECTIONAL RETURNS — {horizon} MINUTES")
        print(f"{'=' * 65}")

        for group_name in ["CONTINUED_BEARISH", "BROKE_BEARISH"]:
            group = subset[subset["group"] == group_name]
            if group.empty:
                print(f"\n{group_name}: no samples")
                continue

            print(f"\n{group_name}")
            print(f"Samples: {len(group)}")
            print(f"Symbols: {group['symbol'].nunique()}")
            print(f"Dates: {group['trading_date'].nunique()}")
            print(f"Win rate: {(group['return_pct'] > 0).mean() * 100:.2f}%")
            print(f"Mean return: {group['return_pct'].mean():+.4f}%")
            print(f"Median return: {group['return_pct'].median():+.4f}%")

        # Equal-weight each stock-day, then compare groups within each
        # date. Each stock-day has at most one event by construction.
        daily = (
            subset.groupby(["trading_date", "group"])["return_pct"]
            .agg(["mean", "count"])
            .reset_index()
        )

        daily_means = daily.pivot(
            index="trading_date", columns="group", values="mean"
        )
        daily_counts = daily.pivot(
            index="trading_date", columns="group", values="count"
        )

        required_groups = ["CONTINUED_BEARISH", "BROKE_BEARISH"]
        for name in required_groups:
            if name not in daily_means.columns:
                daily_means[name] = float("nan")
                daily_counts[name] = 0

        daily_means["difference"] = (
            daily_means["CONTINUED_BEARISH"]
            - daily_means["BROKE_BEARISH"]
        )

        print("\nDATE-BY-DATE COMPARISON")
        print(
            "date       continued_n continued_mean  broke_n broke_mean"
            "      difference"
        )

        for date, row in daily_means.iterrows():
            continued_n = int(daily_counts.loc[date, "CONTINUED_BEARISH"])
            broke_n = int(daily_counts.loc[date, "BROKE_BEARISH"])
            continued_mean = row["CONTINUED_BEARISH"]
            broke_mean = row["BROKE_BEARISH"]
            difference = row["difference"]

            print(
                f"{date}  "
                f"{continued_n:11d} "
                f"{continued_mean:14.4f}  "
                f"{broke_n:7d} "
                f"{broke_mean:10.4f}  "
                f"{difference:+12.4f}"
            )

        matched = daily_means.dropna(subset=["difference"])
        if not matched.empty:
            print("\nMATCHED-DATE SUMMARY")
            print(f"Matched dates: {len(matched)}")
            print(
                "Mean daily difference: "
                f"{matched['difference'].mean():+.4f}%"
            )
            print(
                "Dates continuation performed better: "
                f"{(matched['difference'] > 0).sum()}/{len(matched)}"
            )
        else:
            print("\nNo dates contain both groups.")

    print("\nTEST COMPLETE")
    print(
        "Positive difference means continued bearish observations had "
        "better bearish-direction returns from the same initial timestamp."
    )


if __name__ == "__main__":
    main()
