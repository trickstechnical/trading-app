from __future__ import annotations

from datetime import time
from typing import Any
from zoneinfo import ZoneInfo

from app.models import Candle


INDIA_TZ = ZoneInfo("Asia/Kolkata")

CANDLE_INTERVAL = "5m"
CANDLE_LOOKBACK = 100
MINIMUM_CANDLES = 55

EMA_FAST_PERIOD = 20
EMA_SLOW_PERIOD = 50
ATR_PERIOD = 14
MOMENTUM_PERIOD = 3

# Initial conservative filters. These are strategy parameters,
# not statistically validated trading thresholds.
MIN_MOMENTUM_PCT = 0.0005
MIN_EMA_SPREAD_ATR = 0.10


def calculate_ema(values: list[float], period: int) -> float:
    if len(values) < period:
        raise ValueError(f"At least {period} values are required")

    multiplier = 2 / (period + 1)
    ema = sum(values[:period]) / period

    for value in values[period:]:
        ema = (value * multiplier) + (ema * (1 - multiplier))

    return ema


def calculate_atr(
    candles: list[Candle],
    period: int = ATR_PERIOD,
) -> float:
    if len(candles) < period + 1:
        raise ValueError(f"At least {period + 1} candles are required")

    true_ranges = []

    for index in range(1, len(candles)):
        current = candles[index]
        previous = candles[index - 1]

        true_range = max(
            current.high - current.low,
            abs(current.high - previous.close),
            abs(current.low - previous.close),
        )

        true_ranges.append(true_range)

    recent_ranges = true_ranges[-period:]

    return sum(recent_ranges) / period

def calculate_trend_scores(
    bullish_conditions: dict[str, bool],
    bearish_conditions: dict[str, bool],
) -> dict[str, int]:
    """Count satisfied conditions without changing trend approval rules."""

    return {
        "bullish": sum(bullish_conditions.values()),
        "bearish": sum(bearish_conditions.values()),
        "maximum": len(bullish_conditions),
    }

def analyze_underlying_trend(
    instrument_id: int,
) -> dict[str, Any]:
    """
    Analyze the latest completed 5-minute underlying candles.

    Returns BULLISH, BEARISH or NEUTRAL.
    Does not create or execute orders.
    """

    candles = (
        Candle.query.filter_by(
            instrument_id=instrument_id,
            interval=CANDLE_INTERVAL,
        )
        .order_by(Candle.timestamp.desc())
        .limit(CANDLE_LOOKBACK)
        .all()
    )

    candles.reverse()

    # Keep regular NSE trading-session candles.
    candles = [
        candle
        for candle in candles
        if time(9, 15) <= candle.timestamp.astimezone(INDIA_TZ).time() <= time(15, 25)
    ]

    if len(candles) < MINIMUM_CANDLES:
        return {
            "direction": "NEUTRAL",
            "status": "insufficient_data",
            "reason": (f"At least {MINIMUM_CANDLES} candles are required; found {len(candles)}"),
        }

    closes = [float(candle.close) for candle in candles]

    ema20 = calculate_ema(closes, EMA_FAST_PERIOD)
    ema50 = calculate_ema(closes, EMA_SLOW_PERIOD)
    atr = calculate_atr(candles)

    latest_close = closes[-1]
    previous_close = closes[-1 - MOMENTUM_PERIOD]

    if previous_close <= 0 or atr <= 0:
        return {
            "direction": "NEUTRAL",
            "status": "invalid_data",
            "reason": "Invalid close price or ATR",
        }

    momentum_pct = (latest_close - previous_close) / previous_close

    ema_spread = ema20 - ema50
    ema_spread_atr = abs(ema_spread) / atr

    bullish_conditions = {
        "ema_alignment": ema20 > ema50,
        "price_above_fast_ema": latest_close > ema20,
        "positive_momentum": (momentum_pct >= MIN_MOMENTUM_PCT),
        "sufficient_ema_separation": (ema_spread_atr >= MIN_EMA_SPREAD_ATR),
    }

    bearish_conditions = {
        "ema_alignment": ema20 < ema50,
        "price_below_fast_ema": latest_close < ema20,
        "negative_momentum": (momentum_pct <= -MIN_MOMENTUM_PCT),
        "sufficient_ema_separation": (ema_spread_atr >= MIN_EMA_SPREAD_ATR),
    }

    if all(bullish_conditions.values()):
        direction = "BULLISH"
        option_type = "CE"
        conditions = bullish_conditions

    elif all(bearish_conditions.values()):
        direction = "BEARISH"
        option_type = "PE"
        conditions = bearish_conditions

    else:
        direction = "NEUTRAL"
        option_type = None
        conditions = {
            "bullish": bullish_conditions,
            "bearish": bearish_conditions,
        }

    trend_scores = calculate_trend_scores(
        bullish_conditions,
        bearish_conditions,
    )

    return {
        "direction": direction,
        "option_type": option_type,
        "status": "analyzed",
        "timestamp": candles[-1].timestamp,
        "close": latest_close,
        "ema20": ema20,
        "ema50": ema50,
        "atr14": atr,
        "momentum_pct": momentum_pct,
        "ema_spread_atr": ema_spread_atr,
        "conditions": conditions,
        "candles_analyzed": len(candles),
        "trend_scores": trend_scores,
    }
