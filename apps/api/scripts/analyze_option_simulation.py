
from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[1]
ML_DIR = BASE_DIR / "data" / "ml"

INPUT_FILE = ML_DIR / "options_nonoverlap_simulation.csv"


def main():
    df = pd.read_csv(INPUT_FILE)

    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df["outcome_timestamp"] = pd.to_datetime(
        df["outcome_timestamp"],
        utc=True,
    )

    df["trading_date"] = (
        df["timestamp"]
        .dt.tz_convert("Asia/Kolkata")
        .dt.date
    )

    for threshold in [0.55, 0.60, 0.65]:
        trades = df[df["threshold"] == threshold].copy()

        if trades.empty:
            continue

        trades = trades.sort_values("timestamp")

        print("\n" + "=" * 75)
        print(f"THRESHOLD: {threshold}")
        print("=" * 75)

        # Daily performance
        print("\nDAILY PERFORMANCE")

        daily = trades.groupby("trading_date").agg(
            trades=("gross_r", "count"),
            wins=("label", "sum"),
            total_r=("gross_r", "sum"),
            expectancy=("gross_r", "mean"),
        )

        daily["win_rate_pct"] = (
            daily["wins"] / daily["trades"] * 100
        )

        print(daily.round(3).to_string())

        # Drawdown
        trades["cumulative_r"] = trades["gross_r"].cumsum()

        trades["peak_r"] = trades["cumulative_r"].cummax()

        trades["drawdown_r"] = (
            trades["cumulative_r"] - trades["peak_r"]
        )

        max_drawdown = trades["drawdown_r"].min()

        print("\nRISK METRICS")
        print("Total trades:", len(trades))
        print("Total gross R:", round(trades["gross_r"].sum(), 2))
        print("Average R:", round(trades["gross_r"].mean(), 4))
        print("Maximum drawdown R:", round(max_drawdown, 2))

        # Underlying concentration
        print("\nTOP 10 UNDERLYINGS")

        underlying = trades.groupby("underlying_symbol").agg(
            trades=("gross_r", "count"),
            wins=("label", "sum"),
            total_r=("gross_r", "sum"),
            expectancy=("gross_r", "mean"),
        )

        underlying["win_rate_pct"] = (
            underlying["wins"] / underlying["trades"] * 100
        )

        print(
            underlying.sort_values(
                "total_r",
                ascending=False,
            ).head(10).round(3).to_string()
        )

        positive_underlyings = int(
            (underlying["total_r"] > 0).sum()
        )

        print(
            "\nProfitable underlyings:",
            positive_underlyings,
            "/",
            len(underlying),
        )


if __name__ == "__main__":
    main()
