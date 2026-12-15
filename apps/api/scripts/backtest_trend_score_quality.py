from __future__ import annotations

from pathlib import Path

import pandas as pd


BASE_DIR = Path(__file__).resolve().parents[1]
INPUT_FILE = BASE_DIR / "data/backtests/expanded_trend_observations.csv"
OUTPUT_FILE = BASE_DIR / "data/backtests/trend_score_quality_summary.csv"

PERIODS = {
    "32_STOCK_PERIOD": ("2026-11-11", "2026-11-26"),
    "219_STOCK_PERIOD": ("2026-11-27", "2026-12-02"),
}

HORIZONS = [15, 30, 60]


def load_data() -> pd.DataFrame:
    df = pd.read_csv(INPUT_FILE)

    required = {
        "symbol",
        "trading_date",
        "timestamp",
        "horizon_minutes",
        "bullish_score",
        "bearish_score",
        "bullish_directional_return_pct",
        "bearish_directional_return_pct",
    }

    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Missing CSV columns: {sorted(missing)}")

    df["trading_date"] = pd.to_datetime(
        df["trading_date"]
    ).dt.date

    df["horizon_minutes"] = pd.to_numeric(
        df["horizon_minutes"], errors="coerce"
    )

    for column in [
        "bullish_score",
        "bearish_score",
        "bullish_directional_return_pct",
        "bearish_directional_return_pct",
    ]:
        df[column] = pd.to_numeric(df[column], errors="coerce")

    return df


def build_directional_data(
    df: pd.DataFrame,
    direction: str,
) -> pd.DataFrame:
    if direction == "BULLISH":
        score_column = "bullish_score"
        return_column = "bullish_directional_return_pct"
    else:
        score_column = "bearish_score"
        return_column = "bearish_directional_return_pct"

    result = df[
        [
            "period",
            "symbol",
            "trading_date",
            "timestamp",
            "horizon_minutes",
            score_column,
            return_column,
        ]
    ].copy()

    result = result.rename(
        columns={
            score_column: "score",
            return_column: "directional_return_pct",
        }
    )

    result["direction"] = direction

    result["score_group"] = result["score"].apply(
        lambda score: (
            "SCORE_4"
            if score == 4
            else "SCORE_1_TO_3"
            if score in (1, 2, 3)
            else None
        )
    )

    result = result.dropna(
        subset=[
            "score_group",
            "directional_return_pct",
            "horizon_minutes",
        ]
    )

    return result


def assign_period(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    df["period"] = ""

    for period_name, (start, end) in PERIODS.items():
        start_date = pd.to_datetime(start).date()
        end_date = pd.to_datetime(end).date()

        mask = (
            (df["trading_date"] >= start_date)
            & (df["trading_date"] <= end_date)
        )

        df.loc[mask, "period"] = period_name

    return df[df["period"] != ""].copy()

def calculate_metrics(group: pd.DataFrame) -> dict:
    returns = group["directional_return_pct"]

    return {
        "samples": len(group),
        "symbols": group["symbol"].nunique(),
        "dates": group["trading_date"].nunique(),
        "win_rate_pct": (returns > 0).mean() * 100,
        "average_return_pct": returns.mean(),
        "median_return_pct": returns.median(),
    }


def calculate_balanced_metrics(
    group: pd.DataFrame,
    group_column: str,
) -> dict:
    # First calculate each date's average across stocks.
    daily = (
        group.groupby("trading_date")["directional_return_pct"]
        .agg(
            daily_average_return="mean",
            daily_win_rate=lambda values: (values > 0).mean() * 100,
        )
    )

    # Then give each date equal weight.
    equal_date_return = daily["daily_average_return"].mean()
    equal_date_win_rate = daily["daily_win_rate"].mean()

    # Give each stock equal weight, regardless of its sample count.
    stock = (
        group.groupby("symbol")["directional_return_pct"]
        .agg(
            stock_average_return="mean",
            stock_win_rate=lambda values: (values > 0).mean() * 100,
        )
    )

    return {
        "equal_date_return_pct": equal_date_return,
        "equal_date_win_rate_pct": equal_date_win_rate,
        "equal_stock_return_pct": stock["stock_average_return"].mean(),
        "equal_stock_win_rate_pct": stock["stock_win_rate"].mean(),
    }


def main() -> None:
    df = load_data()
    df = assign_period(df)

    directional = pd.concat(
        [
            build_directional_data(df, "BEARISH"),
            build_directional_data(df, "BULLISH"),
        ],
        ignore_index=True,
    )

    directional = directional[
        directional["horizon_minutes"].isin(HORIZONS)
    ].copy()

    rows = []

    for (period, direction, horizon, score_group), group in (
        directional.groupby(
            ["period", "direction", "horizon_minutes", "score_group"]
        )
    ):
        metrics = calculate_metrics(group)
        balanced = calculate_balanced_metrics(group, score_group)

        rows.append(
            {
                "period": period,
                "direction": direction,
                "horizon_minutes": int(horizon),
                "score_group": score_group,
                **metrics,
                **balanced,
            }
        )

    summary = pd.DataFrame(rows)

    if summary.empty:
        raise ValueError("No observations found for the selected periods.")

    summary = summary.sort_values(
        ["period", "direction", "horizon_minutes", "score_group"]
    )

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(OUTPUT_FILE, index=False)

    display_columns = [
        "period",
        "direction",
        "horizon_minutes",
        "score_group",
        "samples",
        "symbols",
        "dates",
        "win_rate_pct",
        "average_return_pct",
        "median_return_pct",
        "equal_date_return_pct",
        "equal_date_win_rate_pct",
        "equal_stock_return_pct",
        "equal_stock_win_rate_pct",
    ]

    print("\nTREND SCORE QUALITY — HISTORICAL VALIDATION")
    print("=" * 110)

    print(
        summary[display_columns].to_string(
            index=False,
            formatters={
                column: lambda value: f"{value:.4f}"
                for column in [
                    "win_rate_pct",
                    "average_return_pct",
                    "median_return_pct",
                    "equal_date_return_pct",
                    "equal_date_win_rate_pct",
                    "equal_stock_return_pct",
                    "equal_stock_win_rate_pct",
                ]
            },
        )
    )

    print(f"\nSaved summary: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()