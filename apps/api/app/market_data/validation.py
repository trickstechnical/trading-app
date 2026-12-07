
import logging
from datetime import datetime, timezone
from math import isfinite

logger = logging.getLogger(__name__)


def validate_candle(candle: dict) -> dict:
    required = ("timestamp", "open", "high", "low", "close", "volume")
    missing = [key for key in required if key not in candle]

    if missing:
        raise ValueError(f"Missing candle fields: {', '.join(missing)}")

    ts = candle["timestamp"]

    if isinstance(ts, (int, float)):
        ts = datetime.fromtimestamp(ts, tz=timezone.utc)
    elif isinstance(ts, str):
        ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        ts = ts.replace(
            tzinfo=ts.tzinfo or timezone.utc
        ).astimezone(timezone.utc)
    elif isinstance(ts, datetime):
        ts = ts.replace(
            tzinfo=ts.tzinfo or timezone.utc
        ).astimezone(timezone.utc)
    else:
        raise ValueError("Invalid candle timestamp")

    values = {}

    for key in ("open", "high", "low", "close", "volume"):
        try:
            value = float(candle[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid {key}") from exc

        if not isfinite(value):
            raise ValueError(f"{key} must be finite")

        values[key] = value

    prices = [values[k] for k in ("open", "high", "low", "close")]

    if min(prices) <= 0:
        raise ValueError("OHLC prices must be greater than zero")

    if values["high"] < max(prices) or values["low"] > min(prices):
        raise ValueError(
            f"Invalid candle high/low range: "
            f"O={values['open']}, H={values['high']}, "
            f"L={values['low']}, C={values['close']}"
        )

    if values["volume"] < 0:
        raise ValueError("Volume cannot be negative")

    return {"timestamp": ts, **values}


def validate_candles(candles: list[dict], symbol: str = "UNKNOWN") -> list[dict]:
    by_timestamp = {}
    rejected = 0

    for candle in candles:
        try:
            item = validate_candle(candle)
            by_timestamp[item["timestamp"]] = item

        except (ValueError, TypeError, OverflowError, OSError) as exc:
            rejected += 1
            logger.warning(
                "Rejected invalid candle for %s: timestamp=%s, reason=%s",
                symbol,
                candle.get("timestamp"),
                exc,
            )

    if rejected:
        logger.warning(
            "%s: rejected %s of %s candles",
            symbol,
            rejected,
            len(candles),
        )

    return [
        by_timestamp[key]
        for key in sorted(by_timestamp)
    ]
