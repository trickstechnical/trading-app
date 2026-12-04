
import logging

from app.extensions import db
from app.models import OptionCandle
from app.market_data.candle_builder import Candle as LiveCandle

logger = logging.getLogger(__name__)


def save_completed_option_candle(
    live_candle: LiveCandle,
    option_contract_id: int,
) -> None:
    timestamp = live_candle.timestamp

    existing_candle = OptionCandle.query.filter_by(
        option_contract_id=option_contract_id,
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
            OptionCandle(
                option_contract_id=option_contract_id,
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
            "Saved option 5m candle | contract_id=%s | %s | Close=%s",
            option_contract_id,
            timestamp.isoformat(),
            live_candle.close,
        )
    except Exception:
        db.session.rollback()
        logger.exception(
            "Failed to save option candle | contract_id=%s",
            option_contract_id,
        )
        raise
