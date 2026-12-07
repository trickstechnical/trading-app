
from __future__ import annotations

from datetime import time
from math import sqrt
from typing import Any

from app.models import OptionCandle


SESSION_START = time(9, 15)
SESSION_END = time(15, 25)


def _is_regular_session_candle(timestamp) -> bool:
    candle_time = timestamp.time()
    return SESSION_START <= candle_time <= SESSION_END


def _ema_series(values: list[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)

    if len(values) < period:
        return result

    multiplier = 2 / (period + 1)
    ema = sum(values[:period]) / period
    result[period - 1] = ema

    for index in range(period, len(values)):
        ema = (
            values[index] * multiplier
            + ema * (1 - multiplier)
        )
        result[index] = ema

    return result


def _rsi_series(
    closes: list[float],
    period: int = 14,
) -> list[float | None]:
    result: list[float | None] = [None] * len(closes)

    if len(closes) <= period:
        return result

    gains = [
        max(closes[i] - closes[i - 1], 0.0)
        for i in range(1, len(closes))
    ]
    losses = [
        max(closes[i - 1] - closes[i], 0.0)
        for i in range(1, len(closes))
    ]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    def calculate_value(gain: float, loss: float) -> float:
        if loss == 0:
            return 100.0 if gain > 0 else 50.0

        rs = gain / loss
        return 100 - (100 / (1 + rs))

    result[period] = calculate_value(avg_gain, avg_loss)

    for index in range(period + 1, len(closes)):
        change_index = index - 1

        avg_gain = (
            avg_gain * (period - 1) + gains[change_index]
        ) / period

        avg_loss = (
            avg_loss * (period - 1) + losses[change_index]
        ) / period

        result[index] = calculate_value(avg_gain, avg_loss)

    return result


def _atr_series(
    candles: list[dict[str, Any]],
    period: int = 14,
) -> list[float | None]:
    result: list[float | None] = [None] * len(candles)

    if len(candles) <= period:
        return result

    true_ranges = [0.0]

    for index in range(1, len(candles)):
        current = candles[index]
        previous = candles[index - 1]

        true_ranges.append(
            max(
                current["high"] - current["low"],
                abs(current["high"] - previous["close"]),
                abs(current["low"] - previous["close"]),
            )
        )

    atr = sum(true_ranges[1:period + 1]) / period
    result[period] = atr

    for index in range(period + 1, len(candles)):
        atr = (
            atr * (period - 1) + true_ranges[index]
        ) / period

        result[index] = atr

    return result


def _rolling_volatility(
    closes: list[float],
    period: int = 20,
) -> list[float | None]:
    result: list[float | None] = [None] * len(closes)

    returns: list[float] = [0.0]

    for index in range(1, len(closes)):
        returns.append(
            (closes[index] / closes[index - 1]) - 1
        )

    for index in range(period, len(closes)):
        window = returns[index - period + 1:index + 1]
        mean = sum(window) / period

        variance = sum(
            (value - mean) ** 2 for value in window
        ) / period

        result[index] = sqrt(variance)

    return result


def generate_option_features(
    option_contract_id: int,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """
    Generate chronological features using regular-session 5m candles only.
    """

    if limit is not None and limit <= 0:
        raise ValueError("limit must be greater than zero")

    rows = (
        OptionCandle.query
        .filter_by(
            option_contract_id=option_contract_id,
            interval="5m",
        )
        .order_by(OptionCandle.timestamp.asc())
        .all()
    )

    # Exclude candles outside regular NSE trading hours before
    # calculating any indicators.
    rows = [
        row for row in rows
        if _is_regular_session_candle(row.timestamp)
    ]

    if limit is not None:
        rows = rows[-limit:]

    if not rows:
        return []

    candles = [
        {
            "timestamp": row.timestamp,
            "open": float(row.open),
            "high": float(row.high),
            "low": float(row.low),
            "close": float(row.close),
            "volume": float(row.volume),
        }
        for row in rows
    ]

    closes = [candle["close"] for candle in candles]

    is_flat_candles = [
        candle["open"]
        == candle["high"]
        == candle["low"]
        == candle["close"]
        for candle in candles
    ]

    is_zero_volumes = [
        candle["volume"] == 0
        for candle in candles
    ]

    is_nonflat_zero_volumes = [
        is_zero and not is_flat
        for is_zero, is_flat in zip(
            is_zero_volumes,
            is_flat_candles,
        )
    ]

    reliable_volumes = [
        (
            candle["volume"]
            if not is_nonflat_zero
            else None
        )
        for candle, is_nonflat_zero in zip(
            candles,
            is_nonflat_zero_volumes,
        )
    ]

    ema_9 = _ema_series(closes, 9)
    ema_20 = _ema_series(closes, 20)
    ema_50 = _ema_series(closes, 50)

    macd_fast = _ema_series(closes, 12)
    macd_slow = _ema_series(closes, 26)

    macd_values = [
        (
            fast - slow
            if fast is not None and slow is not None
            else None
        )
        for fast, slow in zip(macd_fast, macd_slow)
    ]

    macd_signal_input = [
        value for value in macd_values if value is not None
    ]

    macd_signal_values = _ema_series(macd_signal_input, 9)

    macd_signal: list[float | None] = [None] * len(candles)
    signal_offset = len(candles) - len(macd_signal_input)

    for index, value in enumerate(macd_signal_values):
        macd_signal[signal_offset + index] = value

    rsi_14 = _rsi_series(closes, 14)
    atr_14 = _atr_series(candles, 14)
    volatility_20 = _rolling_volatility(closes, 20)

    features = []

    for index, candle in enumerate(candles):
        previous_close = (
            closes[index - 1] if index > 0 else None
        )

        average_volume = None

        previous_volumes = [
            volume
            for volume in reliable_volumes[max(0, index - 20):index]
            if volume is not None
        ]

        if len(previous_volumes) == 20:
            average_volume = sum(previous_volumes) / 20

        relative_volume = (
            candle["volume"] / average_volume
            if (
                not is_nonflat_zero_volumes[index]
                and average_volume is not None
                and average_volume > 0
            )
            else None
        )

        is_flat = is_flat_candles[index]
        is_zero_volume = is_zero_volumes[index]
        is_nonflat_zero_volume = is_nonflat_zero_volumes[index]

        macd = macd_values[index]
        macd_sig = macd_signal[index]

        features.append(
            {
                "option_contract_id": option_contract_id,
                "timestamp": candle["timestamp"],
                "open": candle["open"],
                "high": candle["high"],
                "low": candle["low"],
                "close": candle["close"],
                "volume": candle["volume"],
                "return_1": (
                    candle["close"] / previous_close - 1
                    if previous_close is not None
                    else None
                ),
                "candle_body": candle["close"] - candle["open"],
                "candle_range": candle["high"] - candle["low"],
                "candle_range_pct": (
                    (candle["high"] - candle["low"])
                    / candle["close"]
                ),
                "ema_9": ema_9[index],
                "ema_20": ema_20[index],
                "ema_50": ema_50[index],
                "rsi_14": rsi_14[index],
                "macd": macd,
                "macd_signal": macd_sig,
                "macd_histogram": (
                    macd - macd_sig
                    if macd is not None and macd_sig is not None
                    else None
                ),
                "atr_14": atr_14[index],
                "volatility_20": volatility_20[index],
                "average_volume_20": average_volume,
                "relative_volume": relative_volume,
                "is_zero_volume": is_zero_volume,
                "is_flat_candle": is_flat,
                "is_nonflat_zero_volume": is_nonflat_zero_volume,
                "volume_quality": (
                    "unreliable"
                    if is_nonflat_zero_volume
                    else "valid"
                ),
            }
        )

    return features
