
from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[1]

INPUT_FILE = (
    BASE_DIR / "data/backtests/expanded_trend_observations.csv"
)
OUTPUT_FILE = (
    BASE_DIR / "data/backtests/expanded_bearish_confirmation.csv"
)

HORIZONS = [15, 30, 60]
EXPECTED_GAP = pd.Timedelta(minutes=60)


def coverage_period(date: str) -> str:
    if date < "2026-11-11":
        return "TWO_SYMBOL_PERIOD"
    if date <= "2026-11-26":
        return "32_SYMBOL_PERIOD"
    if date <= "2026-12-02":
        return "219_SYMBOL_PERIOD"
    return "LATER_34_SYMBOL_PERIOD"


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
        raise ValueError(f"Missing columns: {sorted(missing)}")

    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df["trading_date"] = df["trading_date"].astype(str)
    df["horizon_minutes"] = pd.to_numeric(
        df["horizon_minutes"], errors="coerce"
    )

    # Exactly one row per signal timestamp.
    observations = (
        df[df["horizon_minutes"] == 15]
        .sort_values(["symbol", "trading_date", "timestamp"])
        .drop_duplicates(["symbol", "trading_date", "timestamp"])
        .copy()
    )

    events = []

    for (symbol, date), group in observations.groupby(
        ["symbol", "trading_date"], sort=False
    ):
        group = group.sort_values("timestamp").reset_index(drop=True)

        for index, row in group.iterrows():
            if row["direction"] != "BEARISH":
                continue

            if index + 1 >= len(group):
                continue

            next_row = group.iloc[index + 1]

            if next_row["timestamp"] - row["timestamp"] != EXPECTED_GAP:
                continue

            events.append(
                {
                    "symbol": symbol,
                    "trading_date": date,
                    "initial_timestamp": row["timestamp"],
                    "confirmation_timestamp": next_row["timestamp"],
                    "next_direction": next_row["direction"],
                    "group": (
                        "CONTINUED_BEARISH"
                        if next_row["direction"] == "BEARISH"
                        else "BROKE_BEARISH"
                    ),
                    "coverage_period": coverage_period(date),
                }
            )

            # One initial bearish event per stock-day.
            break

    event_df = pd.DataFrame(events)

    if event_df.empty:
        raise RuntimeError("No eligible continuation events found.")

    print("\nEXPANDED EVENT COUNTS")
    print(f"Events: {len(event_df)}")
    print(f"Symbols: {event_df['symbol'].nunique()}")
    print(f"Dates: {event_df['trading_date'].nunique()}")
    print("\nBy group:")
    print(event_df["group"].value_counts().to_string())

    print("\nBy coverage period and group:")
    print(
        event_df.groupby(["coverage_period", "group"])
        .size()
        .unstack(fill_value=0)
        .to_string()
    )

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
            "timestamp": "entry_timestamp",
            "bearish_directional_return_pct": "return_pct",
        }
    )

    results = event_df.merge(
        outcomes,
        left_on=[
            "symbol",
            "trading_date",
            "confirmation_timestamp",
        ],
        right_on=[
            "symbol",
            "trading_date",
            "entry_timestamp",
        ],
        how="left",
        validate="one_to_many",
    )

    results = results[
        results["horizon_minutes"].isin(HORIZONS)
        & results["return_pct"].notna()
    ].copy()

    results.to_csv(OUTPUT_FILE, index=False)
    print(f"\nSaved: {OUTPUT_FILE}")

    def report(subset: pd.DataFrame, title: str) -> None:
        if subset.empty:
            print(f"\n{title}: no observations")
            return

        print(f"\n{'=' * 72}")
        print(title)
        print(f"{'=' * 72}")

        for horizon in HORIZONS:
            part = subset[subset["horizon_minutes"] == horizon]
            if part.empty:
                continue

            print(f"\n--- {horizon} MINUTES AFTER CONFIRMATION ---")

            for group_name in [
                "CONTINUED_BEARISH",
                "BROKE_BEARISH",
            ]:
                group = part[part["group"] == group_name]

                if group.empty:
                    print(f"{group_name}: no samples")
                    continue

                print(
                    f"{group_name}: "
                    f"n={len(group)}, "
                    f"symbols={group['symbol'].nunique()}, "
                    f"dates={group['trading_date'].nunique()}, "
                    f"win={(group['return_pct'] > 0).mean() * 100:.2f}%, "
                    f"mean={group['return_pct'].mean():+.4f}%, "
                    f"median={group['return_pct'].median():+.4f}%"
                )

            daily = (
                part.groupby(["trading_date", "group"])["return_pct"]
                .mean()
                .unstack("group")
            )

            for name in [
                "CONTINUED_BEARISH",
                "BROKE_BEARISH",
            ]:
                if name not in daily.columns:
                    daily[name] = float("nan")

            daily["difference"] = (
                daily["CONTINUED_BEARISH"]
                - daily["BROKE_BEARISH"]
            )

            matched = daily.dropna(subset=["difference"])

            if not matched.empty:
                print(
                    "Matched-date mean difference: "
                    f"{matched['difference'].mean():+.4f}%"
                )
                print(
                    "Dates continuation won: "
                    f"{(matched['difference'] > 0).sum()}/"
                    f"{len(matched)}"
                )
            else:
                print("No dates contain both groups.")

    report(results, "ALL AVAILABLE HISTORY")

    for period in [
        "32_SYMBOL_PERIOD",
        "219_SYMBOL_PERIOD",
        "LATER_34_SYMBOL_PERIOD",
    ]:
        report(
            results[results["coverage_period"] == period],
            period,
        )

    print("\nTEST COMPLETE")


if __name__ == "__main__":
    main()
