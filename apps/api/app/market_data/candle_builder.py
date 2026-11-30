import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

CANDLE_SECONDS = 5 * 60


@dataclass
class Candle:
    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int = 0


class FiveMinuteCandleBuilder:
    def __init__(self, on_candle: Callable[[Candle], None]):
        self.on_candle = on_candle
        self.current_candles: dict[str, Candle] = {}
        self.last_cumulative_volume: dict[str, int] = {}
        self.last_tick_timestamp: dict[str, int] = {}

    def process_message(self, message: dict | list) -> None:
        """Process one FYERS WebSocket message or a list of messages."""

        if isinstance(message, list):
            for item in message:
                if isinstance(item, dict):
                    self.process_message(item)
            return

        if not isinstance(message, dict):
            return

        # Ignore connection and subscription acknowledgements.
        if message.get("type") not in ("sf", "if"):
            return

        symbol = message.get("symbol")
        ltp = message.get("ltp")

        if not symbol or ltp is None:
            return

        try:
            price = float(ltp)
        except (TypeError, ValueError):
            return

        if price <= 0:
            return

        raw_timestamp = (
            message.get("last_traded_time")
            or message.get("exch_feed_time")
            or message.get("timestamp")
        )

        if raw_timestamp is None:
            logger.warning("Tick has no exchange timestamp: %s", symbol)
            return

        try:
            tick_timestamp = int(raw_timestamp)
        except (TypeError, ValueError):
            logger.warning("Invalid tick timestamp for %s", symbol)
            return

        # Ignore out-of-order ticks.
        previous_timestamp = self.last_tick_timestamp.get(symbol)

        if previous_timestamp is not None and tick_timestamp < previous_timestamp:
            return

        self.last_tick_timestamp[symbol] = tick_timestamp

        # Align candle start to a 5-minute boundary.
        candle_start = (
            tick_timestamp // CANDLE_SECONDS
        ) * CANDLE_SECONDS

        IST = ZoneInfo("Asia/Kolkata")

        candle_datetime = datetime.fromtimestamp(
            candle_start,
            tz=IST,
        )

        # Calculate volume from cumulative daily volume.
        volume_delta = self._get_volume_delta(
            symbol,
            message.get("vol_traded_today")
        )

        current = self.current_candles.get(symbol)

        if current is None:
            self.current_candles[symbol] = Candle(
                symbol=symbol,
                timestamp=candle_datetime,
                open=price,
                high=price,
                low=price,
                close=price,
                volume=volume_delta,
            )
            return

        current_start = int(current.timestamp.timestamp())

        if candle_start < current_start:
            return

        if candle_start > current_start:
            # The previous candle is complete.
            self.on_candle(current)

            # Start the new candle.
            self.current_candles[symbol] = Candle(
                symbol=symbol,
                timestamp=candle_datetime,
                open=price,
                high=price,
                low=price,
                close=price,
                volume=volume_delta,
            )
            return

        # Update the existing candle.
        current.high = max(current.high, price)
        current.low = min(current.low, price)
        current.close = price
        current.volume += volume_delta

    def _get_volume_delta(
        self,
        symbol: str,
        cumulative_volume: int | float | None
    ) -> int:
        if cumulative_volume is None:
            return 0

        try:
            current_volume = int(cumulative_volume)
        except (TypeError, ValueError):
            return 0

        if current_volume < 0:
            return 0

        previous_volume = self.last_cumulative_volume.get(symbol)

        self.last_cumulative_volume[symbol] = current_volume

        # First observed tick establishes the volume baseline.
        if previous_volume is None:
            return 0

        # A reset in cumulative volume is treated as a new baseline.
        if current_volume < previous_volume:
            return current_volume

        return current_volume - previous_volume