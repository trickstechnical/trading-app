
from datetime import timedelta

from app.models import OptionCandle
from app.options.features import (
    _is_regular_session_candle,
    generate_option_features,
)


PREDICTION_HORIZON_MINUTES = 15
CANDLE_INTERVAL_MINUTES = 5
PREDICTION_HORIZON_BARS = (
    PREDICTION_HORIZON_MINUTES // CANDLE_INTERVAL_MINUTES
)

TARGET_ATR_MULTIPLIER = 2.0
STOP_ATR_MULTIPLIER = 1.0


def generate_option_labels(option_contract_id: int) -> list[dict]:
    candles = (
        OptionCandle.query
        .filter_by(
            option_contract_id=option_contract_id,
            interval="5m",
        )
        .order_by(OptionCandle.timestamp.asc())
        .all()
    )

    # Apply exactly the same session filter as feature engineering.
    candles = [
        candle for candle in candles
        if _is_regular_session_candle(candle.timestamp)
    ]

    if not candles:
        return []

    features = generate_option_features(option_contract_id)

    features_by_timestamp = {
        row["timestamp"]: row
        for row in features
    }

    candles_by_timestamp = {
        candle.timestamp: candle
        for candle in candles
    }

    labels = []

    for candle in candles:
        feature = features_by_timestamp.get(candle.timestamp)
        atr = feature["atr_14"] if feature else None

        result = {
            "option_contract_id": option_contract_id,
            "timestamp": candle.timestamp,
            "entry_price": float(candle.close),
            "atr_14": atr,
            "target_price": None,
            "stop_price": None,
            "label": None,
            "label_status": None,
            "outcome_timestamp": None,
            "bars_to_outcome": None,
        }

        if atr is None or atr <= 0:
            result["label_status"] = "missing_atr"
            labels.append(result)
            continue

        entry_price = float(candle.close)

        target_price = (
            entry_price + TARGET_ATR_MULTIPLIER * atr
        )

        stop_price = (
            entry_price - STOP_ATR_MULTIPLIER * atr
        )

        result["target_price"] = target_price
        result["stop_price"] = stop_price

        future_candles = []
        incomplete_status = None

        for future_index in range(1, PREDICTION_HORIZON_BARS + 1):
            expected_timestamp = (
                candle.timestamp
                + timedelta(
                    minutes=CANDLE_INTERVAL_MINUTES * future_index
                )
            )

            # Do not cross the trading session or include after-hours bars.
            if (
                expected_timestamp.date() != candle.timestamp.date()
                or not _is_regular_session_candle(expected_timestamp)
            ):
                incomplete_status = "session_boundary"
                break

            future_candle = candles_by_timestamp.get(expected_timestamp)

            if future_candle is None:
                incomplete_status = "incomplete_future"
                break

            future_candles.append(future_candle)

        if len(future_candles) != PREDICTION_HORIZON_BARS:
            result["label_status"] = (
                incomplete_status or "insufficient_future"
            )
            labels.append(result)
            continue

        for bar_number, future_candle in enumerate(
            future_candles,
            start=1,
        ):
            target_hit = float(future_candle.high) >= target_price
            stop_hit = float(future_candle.low) <= stop_price

            if target_hit and stop_hit:
                result["label_status"] = "ambiguous_same_candle"
                break

            if target_hit:
                result["label"] = 1
                result["label_status"] = "target_hit"
                result["outcome_timestamp"] = future_candle.timestamp
                result["bars_to_outcome"] = bar_number
                break

            if stop_hit:
                result["label"] = 0
                result["label_status"] = "stop_hit"
                result["outcome_timestamp"] = future_candle.timestamp
                result["bars_to_outcome"] = bar_number
                break

        if result["label_status"] is None:
            result["label_status"] = "no_hit_within_horizon"

        labels.append(result)

    return labels
