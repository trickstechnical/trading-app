
import json
import logging

from app.extensions import db
from app.models import Candle, Signal
from app.strategy.signal_engine import generate_signal

logger = logging.getLogger(__name__)

CANDLE_LOOKBACK = 200
MINIMUM_CANDLES = 60


def generate_and_save_signal(instrument_id: int) -> dict | None:
    candles = (
        Candle.query
        .filter_by(
            instrument_id=instrument_id,
            interval="5m",
        )
        .order_by(Candle.timestamp.desc())
        .limit(CANDLE_LOOKBACK)
        .all()
    )

    # Strategy calculations require chronological order.
    candles.reverse()

    if len(candles) < MINIMUM_CANDLES:
        logger.info(
            "Not enough candles for signal generation. Instrument ID: %s",
            instrument_id,
        )
        return None

    candle_data = [
        {
            "timestamp": candle.timestamp,
            "open": candle.open,
            "high": candle.high,
            "low": candle.low,
            "close": candle.close,
            "volume": candle.volume,
        }
        for candle in candles
    ]

    latest_candle = candles[-1]

    try:
        result = generate_signal(candle_data)

        strategy_action = result["signal"]

        action = (
            "WAIT"
            if strategy_action == "HOLD"
            else strategy_action
        )

        if action not in ("BUY", "SELL", "WAIT"):
            raise ValueError(
                f"Unsupported signal action: {action}"
            )

        # Store the complete strategy result as JSON.
        reason = json.dumps(result, default=str)

        existing_signal = Signal.query.filter_by(
            instrument_id=instrument_id,
            candle_timestamp=latest_candle.timestamp,
        ).first()

        if existing_signal:
            existing_signal.action = action
            existing_signal.reason = reason
            saved_signal = existing_signal

        else:
            saved_signal = Signal(
                instrument_id=instrument_id,
                candle_timestamp=latest_candle.timestamp,
                action=action,
                reason=reason,
            )

            db.session.add(saved_signal)

        db.session.commit()

        logger.info(
            "Signal saved | Instrument ID=%s | Action=%s | Candle=%s",
            instrument_id,
            action,
            latest_candle.timestamp,
        )

        return result

    except Exception:
        db.session.rollback()

        logger.exception(
            "Signal generation failed for instrument ID=%s",
            instrument_id,
        )

        return None
