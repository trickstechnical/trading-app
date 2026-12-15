from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[1]

EVENTS_FILE = (
    BASE_DIR / "data/backtests/bearish_continuation_control.csv"
)
OBSERVATIONS_FILE = (
    BASE_DIR / "data/backtests/trend_holdout_observations.csv"
)
OUTPUT_FILE = (
    BASE_DIR / "data/backtests/bearish_confirmation_entry.csv"
)

HORIZONS = [15, 30, 60]


def main() -> None:
    events = pd.read_csv(EVENTS_FILE)
    observations = pd.read_csv(OBSERVATIONS_FILE)

    events["initial_timestamp"] = pd.to_datetime(
        events["initial_timestamp"], utc=True
    )
    events["next_timestamp"] = pd.to_datetime(
        events["next_timestamp"], utc=True
    )
    observations["timestamp"] = pd.to_datetime(
        observations["timestamp"], utc=True
    )

    # The events file has one row per horizon. Reduce it to one
    # continuation/break classification per stock-day event.
    events = events.drop_duplicates(
        ["symbol", "trading_date", "initial_timestamp"]
    )

    events = events[
        [
            "symbol",
            "trading_date",
            "initial_timestamp",
            "next_timestamp",
            "next_direction",
            "group",
        ]
    ].copy()

    outcomes = observations[
        [
            "symbol",
            "trading_date",
            "timestamp",
            "horizon_minutes",
            "bearish_directional_return_pct",
        ]
    ].rename(
        columns={
            "timestamp": "entry_timestamp",
            "bearish_directional_return_pct": "return_pct",
        }
    )

    # Entry is at the next hourly observation, when the group is known.
    results = events.merge(
        outcomes,
        left_on=["symbol", "trading_date", "next_timestamp"],
        right_on=["symbol", "trading_date", "entry_timestamp"],
        how="left",
        validate="one_to_many",
    )

    results = results[
        results["horizon_minutes"].isin(HORIZONS)
        & results["return_pct"].notna()
    ].copy()

    results.to_csv(OUTPUT_FILE, index=False)

    print("\nCONFIRMATION-TIME ENTRY TEST")
    print(f"Events: {len(events)}")
    print(f"Continued bearish: {(events['group'] == 'CONTINUED_BEARISH').sum()}")
    print(f"Broke bearish: {(events['group'] == 'BROKE_BEARISH').sum()}")
    print(f"Saved: {OUTPUT_FILE}")

    for horizon in HORIZONS:
        subset = results[results["horizon_minutes"] == horizon]

        print(f"\n{'=' * 60}")
        print(f"RETURNS FROM CONFIRMATION TIME — {horizon} MINUTES")
        print(f"{'=' * 60}")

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
            print(f"Mean: {group['return_pct'].mean():+.4f}%")
            print(f"Median: {group['return_pct'].median():+.4f}%")

        daily = (
            subset.groupby(["trading_date", "group"])["return_pct"]
            .mean()
            .unstack("group")
        )

        required = ["CONTINUED_BEARISH", "BROKE_BEARISH"]
        for name in required:
            if name not in daily.columns:
                daily[name] = float("nan")

        daily["difference"] = (
            daily["CONTINUED_BEARISH"] - daily["BROKE_BEARISH"]
        )

        matched = daily.dropna(subset=["difference"])

        print("\nDATE-BALANCED COMPARISON")
        print(daily.to_string(float_format=lambda value: f"{value:+.4f}"))

        if not matched.empty:
            print(
                "\nMean matched-date difference: "
                f"{matched['difference'].mean():+.4f}%"
            )
            print(
                "Dates continuation performed better: "
                f"{(matched['difference'] > 0).sum()}/{len(matched)}"
            )

    print("\nTEST COMPLETE")
    print(
        "These are bearish-directional returns from the confirmation "
        "timestamp. The BROKE_BEARISH group is a counterfactual bearish "
        "benchmark, not a recommendation to take bearish trades."
    )


if __name__ == "__main__":
    main()
