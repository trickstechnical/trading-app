
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app

import csv
import statistics
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app import create_app
from app.extensions import db
from app.models import Candle, Instrument


INDIA_TZ = ZoneInfo("Asia/Kolkata")

CANDLE_INTERVAL = "5m"
CANDLE_LOOKBACK = 100
MINIMUM_CANDLES = 55

EMA_FAST_PERIOD = 20
EMA_SLOW_PERIOD = 50
ATR_PERIOD = 14
MOMENTUM_PERIOD = 3

MIN_MOMENTUM_PCT = 0.0005
MIN_EMA_SPREAD_ATR = 0.10

FORWARD_HORIZONS = {
    15: 3,
    30: 6,
    60: 12,
}

OUTPUT_DIR = Path("data/backtests")


def local_timestamp(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=INDIA_TZ)
    return value.astimezone(INDIA_TZ)


def calculate_ema(values: list[float], period: int) -> float:
    multiplier = 2 / (period + 1)
    ema = sum(values[:period]) / period

    for value in values[period:]:
        ema = value * multiplier + ema * (1 - multiplier)

    return ema


def calculate_atr(candles: list[Candle]) -> float:
    true_ranges = []

    for index in range(1, len(candles)):
        current = candles[index]
        previous = candles[index - 1]

        true_ranges.append(
            max(
                current.high - current.low,
                abs(current.high - previous.close),
                abs(current.low - previous.close),
            )
        )

    return sum(true_ranges[-ATR_PERIOD:]) / ATR_PERIOD


def analyze_window(candles: list[Candle]) -> dict[str, Any] | None:
    if len(candles) < MINIMUM_CANDLES:
        return None

    closes = [float(candle.close) for candle in candles]

    ema20 = calculate_ema(closes, EMA_FAST_PERIOD)
    ema50 = calculate_ema(closes, EMA_SLOW_PERIOD)
    atr = calculate_atr(candles)

    latest_close = closes[-1]
    previous_close = closes[-1 - MOMENTUM_PERIOD]

    if previous_close <= 0 or atr <= 0:
        return None

    momentum_pct = (latest_close - previous_close) / previous_close
    ema_spread_atr = abs(ema20 - ema50) / atr

    bullish = {
        "ema_alignment": ema20 > ema50,
        "price_above_fast_ema": latest_close > ema20,
        "positive_momentum": momentum_pct >= MIN_MOMENTUM_PCT,
        "sufficient_ema_separation": ema_spread_atr >= MIN_EMA_SPREAD_ATR,
    }

    bearish = {
        "ema_alignment": ema20 < ema50,
        "price_below_fast_ema": latest_close < ema20,
        "negative_momentum": momentum_pct <= -MIN_MOMENTUM_PCT,
        "sufficient_ema_separation": ema_spread_atr >= MIN_EMA_SPREAD_ATR,
    }

    bullish_score = sum(bullish.values())
    bearish_score = sum(bearish.values())

    direction = "NEUTRAL"

    if all(bullish.values()):
        direction = "BULLISH"
    elif all(bearish.values()):
        direction = "BEARISH"

    return {
        "direction": direction,
        "bullish_score": bullish_score,
        "bearish_score": bearish_score,
        "close": latest_close,
        "ema20": ema20,
        "ema50": ema50,
        "atr14": atr,
        "momentum_pct": momentum_pct,
        "ema_spread_atr": ema_spread_atr,
        "bullish_conditions": bullish,
        "bearish_conditions": bearish,
    }



def evaluate_instrument(instrument: Instrument) -> list[dict[str, Any]]:
    candles = (
        Candle.query.filter_by(
            instrument_id=instrument.id,
            interval=CANDLE_INTERVAL,
        )
        .order_by(Candle.timestamp.asc())
        .all()
    )

    observations = []

    for index, candle in enumerate(candles):
        timestamp = local_timestamp(candle.timestamp)
        candle_time = timestamp.time().replace(tzinfo=None)

        if not (time(9, 15) <= candle_time <= time(15, 25)):
            continue

        # Match the live engine: latest 100 raw candles first,
        # then filter to regular NSE trading-session candles.
        raw_window = candles[
            max(0, index - CANDLE_LOOKBACK + 1): index + 1
        ]

        window = [
            item
            for item in raw_window
            if time(9, 15)
            <= local_timestamp(item.timestamp).time().replace(tzinfo=None)
            <= time(15, 25)
        ]

        if len(window) < MINIMUM_CANDLES:
            continue

        trend = analyze_window(window)

        if trend is None:
            continue

        current_price = float(candle.close)

        if current_price <= 0:
            continue

        for horizon_minutes, bars in FORWARD_HORIZONS.items():
            future_index = index + bars

            if future_index >= len(candles):
                continue

            future_candle = candles[future_index]
            future_timestamp = local_timestamp(future_candle.timestamp)

            # Never cross trading sessions.
            if future_timestamp.date() != timestamp.date():
                continue

            expected_timestamp = timestamp + timedelta(
                minutes=horizon_minutes
            )

            if future_timestamp != expected_timestamp:
                continue

            future_price = float(future_candle.close)

            raw_return_pct = (
                (future_price - current_price) / current_price
            ) * 100

            observations.append({
                "instrument_id": instrument.id,
                "symbol": instrument.symbol,
                "trading_date": timestamp.date().isoformat(),
                "timestamp": timestamp.isoformat(),
                "direction": trend["direction"],
                "bullish_score": trend["bullish_score"],
                "bearish_score": trend["bearish_score"],
                "close": current_price,
                "future_close": future_price,
                "horizon_minutes": horizon_minutes,
                "raw_return_pct": raw_return_pct,
                "bullish_directional_return_pct": raw_return_pct,
                "bearish_directional_return_pct": -raw_return_pct,
                "ema20": trend["ema20"],
                "ema50": trend["ema50"],
                "atr14": trend["atr14"],
                "momentum_pct": trend["momentum_pct"],
                "ema_spread_atr": trend["ema_spread_atr"],
                "bullish_conditions": str(trend["bullish_conditions"]),
                "bearish_conditions": str(trend["bearish_conditions"]),
            })

    return observations


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        print(f"No rows to write: {path}")
        return

    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"Saved {len(rows)} rows: {path}")


def build_summary(
    observations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    groups: dict[tuple[str, int, int], list[dict[str, Any]]] = defaultdict(list)

    for row in observations:
        groups[
            (
                "BULLISH",
                row["bullish_score"],
                row["horizon_minutes"],
            )
        ].append(row)

        groups[
            (
                "BEARISH",
                row["bearish_score"],
                row["horizon_minutes"],
            )
        ].append(row)

    summary = []

    for (direction, score, horizon), rows in sorted(groups.items()):
        if direction == "BULLISH":
            returns = [
                row["bullish_directional_return_pct"] for row in rows
            ]
        else:
            returns = [
                row["bearish_directional_return_pct"] for row in rows
            ]

        summary.append({
            "direction": direction,
            "score": score,
            "maximum_score": 4,
            "horizon_minutes": horizon,
            "sample_count": len(returns),
            "positive_return_count": sum(value > 0 for value in returns),
            "negative_return_count": sum(value < 0 for value in returns),
            "win_rate_pct": (
                sum(value > 0 for value in returns) / len(returns) * 100
            ),
            "average_directional_return_pct": statistics.mean(returns),
            "median_directional_return_pct": statistics.median(returns),
        })

    return summary


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    app = create_app(start_paper_scheduler=False)

    with app.app_context():
        instruments = (
            Instrument.query.filter(
                Instrument.exchange == "NSE",
                Instrument.tradable.is_(True),
                Instrument.symbol.like("%-EQ"),
            )
            .order_by(Instrument.symbol.asc())
            .all()
        )

        all_observations = []

        print(f"Found {len(instruments)} NSE equity instruments.")

        for instrument in instruments:
            rows = evaluate_instrument(instrument)
            all_observations.extend(rows)

            print(
                f"{instrument.symbol}: "
                f"{len(rows)} observations"
            )

        summary = build_summary(all_observations)

        write_csv(
            OUTPUT_DIR / "underlying_trend_observations.csv",
            all_observations,
        )

        write_csv(
            OUTPUT_DIR / "underlying_trend_summary.csv",
            summary,
        )

        print()
        print(f"Total observations: {len(all_observations)}")
        print(f"Summary groups: {len(summary)}")
        print("Historical trend evaluation completed.")


if __name__ == "__main__":
    main()
