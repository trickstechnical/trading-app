
from __future__ import annotations

import sys
from collections import defaultdict
from datetime import timedelta, time
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from app.models import Candle, Instrument


BASE_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = BASE_DIR / "data/backtests"

NIFTY_SYMBOL = "NSE:NIFTY50-INDEX"
INTERVAL = "5m"

LOOKBACKS = [15, 30, 60]
FORWARD_HORIZONS = [15, 30, 60]

PRIMARY_DATES = {
    "2026-11-27",
    "2026-11-30",
    "2026-12-01",
    "2026-12-02",
}

SUPPLEMENTARY_DATES = {
    "2026-12-11",
    "2026-12-14",
    "2026-12-15",
}

ALL_DATES = PRIMARY_DATES | SUPPLEMENTARY_DATES

INDIA_TZ = ZoneInfo("Asia/Kolkata")
SESSION_START = time(9, 15)
SESSION_END = time(15, 25)


def is_session_timestamp(timestamp) -> bool:
    local = timestamp.astimezone(INDIA_TZ)
    return SESSION_START <= local.time() <= SESSION_END


def same_session(timestamp, other_timestamp) -> bool:
    local = timestamp.astimezone(INDIA_TZ)
    other_local = other_timestamp.astimezone(INDIA_TZ)

    return (
        local.date() == other_local.date()
        and is_session_timestamp(timestamp)
        and is_session_timestamp(other_timestamp)
    )


def get_return(current: float, previous: float) -> float | None:
    if previous <= 0:
        return None

    return (current / previous - 1) * 100


def build_observations():
    app = create_app(start_paper_scheduler=False)

    with app.app_context():
        rows = (
            Candle.query
            .join(Instrument, Candle.instrument_id == Instrument.id)
            .with_entities(Candle, Instrument.symbol)
            .filter(Candle.interval == INTERVAL)
            .order_by(Candle.instrument_id, Candle.timestamp)
            .all()
        )

        grouped = defaultdict(list)
        symbols = {}

        for candle, symbol in rows:
            local_date = (
                candle.timestamp.astimezone(INDIA_TZ)
                .date()
                .isoformat()
            )

            if local_date not in ALL_DATES:
                continue

            grouped[candle.instrument_id].append(candle)
            symbols[candle.instrument_id] = symbol

    nifty_candles = None

    for instrument_id, candles in grouped.items():
        if symbols[instrument_id] == NIFTY_SYMBOL:
            nifty_candles = candles
            break

    if not nifty_candles:
        raise RuntimeError("NIFTY 50 candles were not found.")

    nifty_by_timestamp = {
        candle.timestamp: candle
        for candle in nifty_candles
    }

    observations = []

    stock_instruments = {
        instrument_id: candles
        for instrument_id, candles in grouped.items()
        if symbols[instrument_id] != NIFTY_SYMBOL
    }

    for instrument_id, candles in stock_instruments.items():
        candles.sort(key=lambda candle: candle.timestamp)

        stock_by_timestamp = {
            candle.timestamp: candle
            for candle in candles
        }

        symbol = symbols[instrument_id]

        for timestamp, current_stock in stock_by_timestamp.items():
            if not is_session_timestamp(timestamp):
                continue

            nifty_current = nifty_by_timestamp.get(timestamp)

            if nifty_current is None:
                continue

            local_date = (
                timestamp.astimezone(INDIA_TZ)
                .date()
                .isoformat()
            )

            period = (
                "PRIMARY"
                if local_date in PRIMARY_DATES
                else "SUPPLEMENTARY"
            )

            for lookback in LOOKBACKS:
                previous_timestamp = timestamp - timedelta(
                    minutes=lookback
                )

                if not same_session(timestamp, previous_timestamp):
                    continue

                previous_stock = stock_by_timestamp.get(
                    previous_timestamp
                )
                previous_nifty = nifty_by_timestamp.get(
                    previous_timestamp
                )

                if previous_stock is None or previous_nifty is None:
                    continue

                stock_trailing_return = get_return(
                    float(current_stock.close),
                    float(previous_stock.close),
                )

                nifty_trailing_return = get_return(
                    float(nifty_current.close),
                    float(previous_nifty.close),
                )

                if (
                    stock_trailing_return is None
                    or nifty_trailing_return is None
                ):
                    continue

                relative_strength = (
                    stock_trailing_return - nifty_trailing_return
                )

                for horizon in FORWARD_HORIZONS:
                    future_timestamp = timestamp + timedelta(
                        minutes=horizon
                    )

                    if not same_session(timestamp, future_timestamp):
                        continue

                    future_stock = stock_by_timestamp.get(
                        future_timestamp
                    )
                    future_nifty = nifty_by_timestamp.get(
                        future_timestamp
                    )

                    if future_stock is None or future_nifty is None:
                        continue

                    stock_future_return = get_return(
                        float(future_stock.close),
                        float(current_stock.close),
                    )

                    nifty_future_return = get_return(
                        float(future_nifty.close),
                        float(nifty_current.close),
                    )

                    if (
                        stock_future_return is None
                        or nifty_future_return is None
                    ):
                        continue

                    observations.append({
                        "instrument_id": instrument_id,
                        "symbol": symbol,
                        "trading_date": local_date,
                        "timestamp": timestamp.isoformat(),
                        "period": period,
                        "lookback_minutes": lookback,
                        "forward_minutes": horizon,
                        "stock_trailing_return_pct": stock_trailing_return,
                        "nifty_trailing_return_pct": nifty_trailing_return,
                        "relative_strength_pct": relative_strength,
                        "stock_future_return_pct": stock_future_return,
                        "nifty_future_return_pct": nifty_future_return,
                        "future_excess_return_pct": (
                            stock_future_return - nifty_future_return
                        ),
                    })

    if not observations:
        raise RuntimeError("No relative-strength observations generated.")

    return pd.DataFrame(observations), len(rows), len(stock_instruments)


def add_relative_strength_ranks(df: pd.DataFrame) -> pd.DataFrame:
    # Rank stocks against peers at the same timestamp and lookback.
    group_columns = ["timestamp", "lookback_minutes"]

    df["relative_strength_rank"] = (
        df.groupby(group_columns)["relative_strength_pct"]
        .rank(method="average", pct=True)
    )

    quintile = np.ceil(df["relative_strength_rank"] * 5)
    df["relative_strength_quintile"] = (
        quintile.clip(1, 5).astype(int)
    )

    df["relative_strength_group"] = (
        "Q" + df["relative_strength_quintile"].astype(str)
    )

    return df


def build_summary(df: pd.DataFrame) -> pd.DataFrame:
    group_columns = [
        "period",
        "lookback_minutes",
        "forward_minutes",
        "relative_strength_group",
    ]

    pooled = (
        df.groupby(group_columns)
        .agg(
            sample_count=("symbol", "size"),
            unique_stocks=("symbol", "nunique"),
            unique_dates=("trading_date", "nunique"),
            average_relative_strength_pct=(
                "relative_strength_pct", "mean"
            ),
            average_stock_return_pct=(
                "stock_future_return_pct", "mean"
            ),
            median_stock_return_pct=(
                "stock_future_return_pct", "median"
            ),
            stock_win_rate_pct=(
                "stock_future_return_pct",
                lambda x: (x > 0).mean() * 100,
            ),
            average_future_excess_return_pct=(
                "future_excess_return_pct", "mean"
            ),
            excess_win_rate_pct=(
                "future_excess_return_pct",
                lambda x: (x > 0).mean() * 100,
            ),
        )
        .reset_index()
    )

    daily = (
        df.groupby(group_columns + ["trading_date"])
        .agg(
            daily_stock_return_pct=("stock_future_return_pct", "mean"),
            daily_excess_return_pct=("future_excess_return_pct", "mean"),
        )
        .reset_index()
    )

    equal_date = (
        daily.groupby(group_columns)
        .agg(
            equal_date_stock_return_pct=(
                "daily_stock_return_pct", "mean"
            ),
            equal_date_excess_return_pct=(
                "daily_excess_return_pct", "mean"
            ),
            positive_stock_dates=(
                "daily_stock_return_pct",
                lambda x: (x > 0).sum(),
            ),
            positive_excess_dates=(
                "daily_excess_return_pct",
                lambda x: (x > 0).sum(),
            ),
        )
        .reset_index()
    )

    stock_daily = (
        df.groupby(group_columns + ["trading_date", "symbol"])
        .agg(
            stock_return_pct=("stock_future_return_pct", "mean"),
            excess_return_pct=("future_excess_return_pct", "mean"),
        )
        .reset_index()
    )

    equal_stock = (
        stock_daily.groupby(group_columns)
        .agg(
            equal_stock_return_pct=("stock_return_pct", "mean"),
            equal_stock_excess_return_pct=("excess_return_pct", "mean"),
        )
        .reset_index()
    )

    return (
        pooled.merge(equal_date, on=group_columns)
        .merge(equal_stock, on=group_columns)
        .sort_values(group_columns)
    )


def build_correlation_summary(df: pd.DataFrame) -> pd.DataFrame:
    rows = []

    group_columns = [
        "period",
        "lookback_minutes",
        "forward_minutes",
    ]

    for keys, group in df.groupby(group_columns):
        rows.append({
            "period": keys[0],
            "lookback_minutes": keys[1],
            "forward_minutes": keys[2],
            "sample_count": len(group),
            "spearman_stock_return": group[
                "relative_strength_pct"
            ].corr(
                group["stock_future_return_pct"],
                method="spearman",
            ),
            "spearman_future_excess_return": group[
                "relative_strength_pct"
            ].corr(
                group["future_excess_return_pct"],
                method="spearman",
            ),
            "pearson_stock_return": group[
                "relative_strength_pct"
            ].corr(
                group["stock_future_return_pct"],
                method="pearson",
            ),
            "pearson_future_excess_return": group[
                "relative_strength_pct"
            ].corr(
                group["future_excess_return_pct"],
                method="pearson",
            ),
        })

    return pd.DataFrame(rows)


def main():
    df, raw_candle_count, stock_instrument_count = build_observations()

    df = add_relative_strength_ranks(df)

    summary = build_summary(df)
    correlations = build_correlation_summary(df)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    observations_path = (
        OUTPUT_DIR / "relative_strength_observations.csv"
    )
    summary_path = (
        OUTPUT_DIR / "relative_strength_summary.csv"
    )
    correlations_path = (
        OUTPUT_DIR / "relative_strength_correlations.csv"
    )

    df.to_csv(observations_path, index=False)
    summary.to_csv(summary_path, index=False)
    correlations.to_csv(correlations_path, index=False)

    print("\nRELATIVE STRENGTH BACKTEST COVERAGE")
    print("Raw candles loaded:", raw_candle_count)
    print("Stock instruments:", stock_instrument_count)
    print("Observations:", len(df))
    print("Unique timestamps:", df["timestamp"].nunique())
    print("Unique stocks:", df["symbol"].nunique())

    print("\nPERIOD COVERAGE")
    print(
        df.groupby("period")
        .agg(
            observations=("symbol", "size"),
            stocks=("symbol", "nunique"),
            dates=("trading_date", "nunique"),
            timestamps=("timestamp", "nunique"),
        )
        .to_string()
    )

    print("\nRELATIVE STRENGTH QUINTILE RESULTS")
    display_columns = [
        "period",
        "lookback_minutes",
        "forward_minutes",
        "relative_strength_group",
        "sample_count",
        "unique_stocks",
        "unique_dates",
        "stock_win_rate_pct",
        "average_stock_return_pct",
        "average_future_excess_return_pct",
        "equal_date_excess_return_pct",
        "equal_stock_excess_return_pct",
    ]

    print(
        summary[display_columns]
        .round(4)
        .to_string(index=False)
    )

    print("\nCONTINUOUS RELATIVE STRENGTH CORRELATIONS")
    print(correlations.round(4).to_string(index=False))

    print("\nSAVED FILES")
    print(observations_path)
    print(summary_path)
    print(correlations_path)


if __name__ == "__main__":
    main()
