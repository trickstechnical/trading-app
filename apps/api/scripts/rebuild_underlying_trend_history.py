
from __future__ import annotations

import sys
from collections import defaultdict
from datetime import timedelta, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from app.models import Candle, Instrument
from app.options.trend_engine import (
    ATR_PERIOD,
    CANDLE_INTERVAL,
    CANDLE_LOOKBACK,
    EMA_FAST_PERIOD,
    EMA_SLOW_PERIOD,
    INDIA_TZ,
    MIN_EMA_SPREAD_ATR,
    MINIMUM_CANDLES,
    MIN_MOMENTUM_PCT,
    MOMENTUM_PERIOD,
    calculate_atr,
    calculate_ema,
)

BASE_DIR = Path(__file__).resolve().parents[1]
OUTPUT_FILE = BASE_DIR / "data/backtests/expanded_trend_observations.csv"

HORIZONS = [15, 30, 60]
SESSION_START = time(9, 15)
SESSION_END = time(15, 25)


def is_hourly_sample(timestamp) -> bool:
    local = timestamp.astimezone(INDIA_TZ)
    minutes_from_open = (
        local.hour * 60 + local.minute - (9 * 60 + 15)
    )
    return (
        SESSION_START <= local.time() <= SESSION_END
        and minutes_from_open >= 0
        and minutes_from_open % 60 == 0
    )


def analyze_history(candles: list[Candle]) -> dict | None:
    # Match the production engine: take the latest 100 raw candles
    # first, then filter to regular NSE session candles.
    window = candles[-CANDLE_LOOKBACK:]

    session_candles = [
        candle
        for candle in window
        if SESSION_START
        <= candle.timestamp.astimezone(INDIA_TZ).time()
        <= SESSION_END
    ]

    if len(session_candles) < MINIMUM_CANDLES:
        return None

    closes = [float(candle.close) for candle in session_candles]

    ema20 = calculate_ema(closes, EMA_FAST_PERIOD)
    ema50 = calculate_ema(closes, EMA_SLOW_PERIOD)
    atr = calculate_atr(session_candles, ATR_PERIOD)

    latest_close = closes[-1]
    previous_close = closes[-1 - MOMENTUM_PERIOD]

    if previous_close <= 0 or atr <= 0:
        return None

    momentum_pct = (latest_close - previous_close) / previous_close
    ema_spread = ema20 - ema50
    ema_spread_atr = abs(ema_spread) / atr

    bullish_conditions = {
        "ema_alignment": ema20 > ema50,
        "price_above_fast_ema": latest_close > ema20,
        "positive_momentum": momentum_pct >= MIN_MOMENTUM_PCT,
        "sufficient_ema_separation": (
            ema_spread_atr >= MIN_EMA_SPREAD_ATR
        ),
    }

    bearish_conditions = {
        "ema_alignment": ema20 < ema50,
        "price_below_fast_ema": latest_close < ema20,
        "negative_momentum": momentum_pct <= -MIN_MOMENTUM_PCT,
        "sufficient_ema_separation": (
            ema_spread_atr >= MIN_EMA_SPREAD_ATR
        ),
    }

    bullish_score = sum(bullish_conditions.values())
    bearish_score = sum(bearish_conditions.values())

    if all(bullish_conditions.values()):
        direction = "BULLISH"
    elif all(bearish_conditions.values()):
        direction = "BEARISH"
    else:
        direction = "NEUTRAL"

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
        "bullish_conditions": sum(bullish_conditions.values()),
        "bearish_conditions": sum(bearish_conditions.values()),
    }


def main() -> None:
    app = create_app(start_paper_scheduler=False)

    with app.app_context():
        rows = (
            Candle.query
            .join(Instrument, Candle.instrument_id == Instrument.id)
            .with_entities(Candle, Instrument.symbol)
            .filter(Candle.interval == CANDLE_INTERVAL)
            .order_by(Candle.instrument_id, Candle.timestamp)
            .all()
        )

        grouped = defaultdict(list)
        symbols = {}

        for candle, symbol in rows:
            grouped[candle.instrument_id].append(candle)
            symbols[candle.instrument_id] = symbol

    observations = []

    for instrument_id, candles in grouped.items():
        candles.sort(key=lambda candle: candle.timestamp)

        # Exact timestamp lookup prevents approximate forward joins.
        candle_by_timestamp = {
            candle.timestamp: candle for candle in candles
        }

        for index, candle in enumerate(candles):
            timestamp = candle.timestamp
            local_timestamp = timestamp.astimezone(INDIA_TZ)

            if not is_hourly_sample(timestamp):
                continue

            analysis = analyze_history(candles[: index + 1])
            if analysis is None:
                continue

            trading_date = local_timestamp.date().isoformat()

            for horizon in HORIZONS:
                future_timestamp = timestamp + timedelta(minutes=horizon)
                future_candle = candle_by_timestamp.get(future_timestamp)

                if future_candle is None:
                    continue

                future_local = future_timestamp.astimezone(INDIA_TZ)

                # Do not carry a forward return into another session.
                if future_local.date() != local_timestamp.date():
                    continue

                if not (
                    SESSION_START
                    <= future_local.time()
                    <= SESSION_END
                ):
                    continue

                future_close = float(future_candle.close)
                close = analysis["close"]

                raw_return = (future_close - close) / close * 100

                observations.append(
                    {
                        "instrument_id": instrument_id,
                        "symbol": symbols[instrument_id],
                        "trading_date": trading_date,
                        "timestamp": timestamp.isoformat(),
                        "direction": analysis["direction"],
                        "bullish_score": analysis["bullish_score"],
                        "bearish_score": analysis["bearish_score"],
                        "close": close,
                        "future_close": future_close,
                        "horizon_minutes": horizon,
                        "raw_return_pct": raw_return,
                        "bullish_directional_return_pct": raw_return,
                        "bearish_directional_return_pct": -raw_return,
                        "ema20": analysis["ema20"],
                        "ema50": analysis["ema50"],
                        "atr14": analysis["atr14"],
                        "momentum_pct": analysis["momentum_pct"],
                        "ema_spread_atr": analysis["ema_spread_atr"],
                        "bullish_conditions": analysis["bullish_conditions"],
                        "bearish_conditions": analysis["bearish_conditions"],
                    }
                )

    if not observations:
        raise RuntimeError("No historical observations were generated.")

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    result = pd.DataFrame(observations)
    result.to_csv(OUTPUT_FILE, index=False)

    print("\nEXPANDED UNDERLYING TREND HISTORY")
    print(f"Raw candles loaded: {len(rows)}")
    print(f"Instruments: {len(grouped)}")
    print(f"Observations: {len(result)}")
    print(f"Unique signal timestamps: {result['timestamp'].nunique()}")
    print(f"Trading dates: {result['trading_date'].nunique()}")
    print(f"First date: {result['trading_date'].min()}")
    print(f"Last date: {result['trading_date'].max()}")

    print("\nOBSERVATIONS BY DATE")
    print(
        result.groupby("trading_date")
        .agg(
            symbols=("symbol", "nunique"),
            observations=("timestamp", "nunique"),
            rows=("timestamp", "size"),
        )
        .to_string()
    )

    print("\nDIRECTION COUNTS")
    print(result.groupby(["horizon_minutes", "direction"]).size().to_string())

    print(f"\nSaved: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
