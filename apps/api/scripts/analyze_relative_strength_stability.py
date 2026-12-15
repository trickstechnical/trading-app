from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parents[1]
INPUT = BASE_DIR / "data/backtests/relative_strength_observations.csv"

df = pd.read_csv(INPUT)
df["trading_date"] = pd.to_datetime(df["trading_date"]).dt.date

metrics = [
    "future_excess_return_pct",
]

# Check the actual column names before running.
print("COLUMNS:", df.columns.tolist())

for lookback in [15, 30, 60]:
    for horizon in [15, 30, 60]:
        subset = df[
            (df["lookback_minutes"] == lookback)
            & (df["forward_minutes"] == horizon)
        ]

        daily = (
            subset.groupby(
                ["period", "trading_date", "relative_strength_group"]
            )[metrics]
            .mean()
            .unstack("relative_strength_group")
        )

        print(f"\n{'=' * 75}")
        print(f"LOOKBACK {lookback}m | FORWARD {horizon}m")
        print("=" * 75)

        for metric in metrics:
            if (metric, "Q1") not in daily.columns or (
                metric, "Q5"
            ) not in daily.columns:
                continue

            spread = daily[(metric, "Q5")] - daily[(metric, "Q1")]
            result = spread.rename("Q5_MINUS_Q1").reset_index()

            print(f"\n{metric}")
            print(result.to_string(index=False))

            for period, group in result.groupby("period"):
                values = group["Q5_MINUS_Q1"].dropna()
                print(
                    f"{period}: dates={len(values)}, "
                    f"positive_dates={(values > 0).sum()}, "
                    f"negative_dates={(values < 0).sum()}, "
                    f"mean_spread={values.mean():.5f}%"
                )