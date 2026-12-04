
import logging
import math
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from app.extensions import db
from app.models import OptionMarketSnapshot

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")

SNAPSHOT_UPDATE_INTERVAL = 5


def _get_number(message, field, converter=float):
    """Convert an optional market-data field safely."""
    value = message.get(field)

    if value is None:
        return None

    try:
        result = converter(value)

        if isinstance(result, float) and not math.isfinite(result):
            return None

        return result

    except (TypeError, ValueError, OverflowError):
        logger.warning(
            "Invalid option market-data field %s=%s",
            field,
            value,
        )
        return None


def _get_snapshot_timestamp(message):
    """
    Use the exchange feed timestamp when available.
    Fall back to the current IST time.
    """
    timestamp = message.get("exch_feed_time")

    if timestamp is None:
        timestamp = message.get("last_traded_time")

    try:
        if timestamp is not None:
            return datetime.fromtimestamp(
                float(timestamp),
                tz=IST,
            )
    except (TypeError, ValueError, OSError):
        logger.warning(
            "Invalid option feed timestamp: %s",
            timestamp,
        )

    return datetime.now(IST)


def save_option_market_snapshot(
    message: dict,
    option_contract_id: int,
    last_saved_at: dict[int, float],
) -> bool:
    """
    Save the latest option quote.

    Updates each contract at most once every five seconds.
    Returns True when a database update was performed.
    """

    now_monotonic = time.monotonic()
    previous_save = last_saved_at.get(option_contract_id)

    if (
        previous_save is not None
        and now_monotonic - previous_save < SNAPSHOT_UPDATE_INTERVAL
    ):
        return False

    timestamp = _get_snapshot_timestamp(message)

    fields = {
        "ltp": _get_number(message, "ltp"),
        "volume_traded_today": _get_number(
            message,
            "vol_traded_today",
            int,
        ),
        "last_traded_qty": _get_number(
            message,
            "last_traded_qty",
            int,
        ),
        "avg_trade_price": _get_number(
            message,
            "avg_trade_price",
        ),
        "bid_price": _get_number(message, "bid_price"),
        "ask_price": _get_number(message, "ask_price"),
        "bid_size": _get_number(message, "bid_size", int),
        "ask_size": _get_number(message, "ask_size", int),
        "total_buy_qty": _get_number(
            message,
            "tot_buy_qty",
            int,
        ),
        "total_sell_qty": _get_number(
            message,
            "tot_sell_qty",
            int,
        ),
        "open_price": _get_number(message, "open_price"),
        "high_price": _get_number(message, "high_price"),
        "low_price": _get_number(message, "low_price"),
        "prev_close_price": _get_number(
            message,
            "prev_close_price",
        ),
        "open_interest": _get_number(
            message,
            "oi",
            int,
        ),
        "implied_volatility": _get_number(
            message,
            "iv",
        ),
    }

    # Reject clearly invalid market values.
    for field in (
        "ltp",
        "bid_price",
        "ask_price",
        "avg_trade_price",
        "open_price",
        "high_price",
        "low_price",
        "prev_close_price",
    ):
        value = fields[field]

        if value is not None and value < 0:
            logger.warning(
                "Ignoring invalid negative %s=%s for contract %s",
                field,
                value,
                option_contract_id,
            )
            fields[field] = None

    try:
        snapshot = OptionMarketSnapshot.query.filter_by(
            option_contract_id=option_contract_id,
        ).first()

        if snapshot is None:
            snapshot = OptionMarketSnapshot(
                option_contract_id=option_contract_id,
                timestamp=timestamp,
            )
            db.session.add(snapshot)

        snapshot.timestamp = timestamp

        # Preserve previously stored optional fields when the
        # current WebSocket message does not contain them.
        for field, value in fields.items():
            if value is not None:
                setattr(snapshot, field, value)

        db.session.commit()

        last_saved_at[option_contract_id] = now_monotonic

        logger.debug(
            "Saved option market snapshot | contract_id=%s | "
            "LTP=%s | Bid=%s | Ask=%s",
            option_contract_id,
            fields["ltp"],
            fields["bid_price"],
            fields["ask_price"],
        )

        return True

    except Exception:
        db.session.rollback()
        logger.exception(
            "Failed to save option market snapshot | contract_id=%s",
            option_contract_id,
        )
        raise


def _parse_option_chain_value(value, integer=False):
    """Parse and validate an OI or IV value from the option chain."""
    if value is None:
        return None

    try:
        number = float(value)

        if not math.isfinite(number) or number < 0:
            return None

        if integer:
            if not number.is_integer():
                return None
            return int(number)

        return number

    except (TypeError, ValueError, OverflowError):
        return None


def update_option_chain_snapshots(
    response: dict,
    symbol_to_contract_id: dict[str, int],
) -> dict[str, int]:
    """
    Update OI and IV for existing option market snapshots.

    Matches FYERS option-chain symbols against OptionContract.symbol.
    Does not overwrite quote fields or the snapshot timestamp.

    Returns counts for matched, updated, and skipped entries.
    """

    data = response.get("data", {})
    options_chain = data.get("optionsChain", [])

    if not isinstance(options_chain, list):
        raise ValueError("Invalid FYERS optionsChain response")

    matched = 0
    updated = 0
    skipped = 0

    chain_symbols = {
        option.get("symbol")
        for option in options_chain
        if option.get("symbol")
    }

    contract_ids = {
        symbol_to_contract_id[symbol]
        for symbol in chain_symbols
        if symbol in symbol_to_contract_id
    }

    if not contract_ids:
        return {
            "matched": 0,
            "updated": 0,
            "skipped": len(options_chain),
        }

    try:
        snapshots = OptionMarketSnapshot.query.filter(
            OptionMarketSnapshot.option_contract_id.in_(contract_ids)
        ).all()

        snapshots_by_contract_id = {
            snapshot.option_contract_id: snapshot
            for snapshot in snapshots
        }

        for option in options_chain:
            symbol = option.get("symbol")

            if not symbol:
                skipped += 1
                continue

            contract_id = symbol_to_contract_id.get(symbol)

            if contract_id is None:
                skipped += 1
                continue

            snapshot = snapshots_by_contract_id.get(contract_id)

            # The contract may not have received a WebSocket quote yet.
            if snapshot is None:
                skipped += 1
                continue

            matched += 1

            oi = _parse_option_chain_value(
                option.get("oi"),
                integer=True,
            )

            greeks = option.get("greeks") or {}

            iv = _parse_option_chain_value(
                greeks.get("iv"),
            )

            has_update = False

            if oi is not None:
                snapshot.open_interest = oi
                has_update = True

            if iv is not None:
                snapshot.implied_volatility = iv
                has_update = True

            if has_update:
                updated += 1

        if updated:
            db.session.commit()

        logger.info(
            "Option-chain snapshot update complete | "
            "matched=%s | updated=%s | skipped=%s",
            matched,
            updated,
            skipped,
        )

        return {
            "matched": matched,
            "updated": updated,
            "skipped": skipped,
        }

    except Exception:
        db.session.rollback()
        logger.exception("Failed to update option-chain snapshots")
        raise
