
import logging

from app.extensions import db
from app.models import Candle, Instrument
from app.market_data.candle_builder import Candle as LiveCandle
from app.strategy.signal_service import generate_and_save_signal

logger = logging.getLogger(__name__)


def save_completed_candle(
    live_candle: LiveCandle,
    generate_signal: bool = True,
) -> None:
    instrument = Instrument.query.filter_by(
        symbol=live_candle.symbol
    ).first()

    if instrument is None:
        logger.error("Instrument not found: %s", live_candle.symbol)
        return

    # Preserve the timezone-aware IST timestamp.
    timestamp = live_candle.timestamp

    existing_candle = Candle.query.filter_by(
        instrument_id=instrument.id,
        timestamp=timestamp,
        interval="5m",
    ).first()

    if existing_candle:
        existing_candle.open = live_candle.open
        existing_candle.high = live_candle.high
        existing_candle.low = live_candle.low
        existing_candle.close = live_candle.close
        existing_candle.volume = live_candle.volume
    else:
        db.session.add(
            Candle(
                instrument_id=instrument.id,
                timestamp=timestamp,
                interval="5m",
                open=live_candle.open,
                high=live_candle.high,
                low=live_candle.low,
                close=live_candle.close,
                volume=live_candle.volume,
            )
        )

    try:
        db.session.commit()

        logger.info(
            "Saved 5m candle | %s | %s | Close=%s",
            live_candle.symbol,
            timestamp.isoformat(),
            live_candle.close,
        )
    except Exception:
        db.session.rollback()
        logger.exception(
            "Failed to save candle for %s",
            live_candle.symbol,
        )
        raise

    if not generate_signal:
        return

    try:
        generate_and_save_signal(instrument.id)
    except Exception:
        logger.exception(
            "Failed to generate signal for %s",
            live_candle.symbol,
        )
