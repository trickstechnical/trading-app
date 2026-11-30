
import logging
import os
from datetime import datetime, timezone

from fyers_apiv3.FyersWebsocket import data_ws

from app.market_data.candle_builder import FiveMinuteCandleBuilder
from app.market_data.candle_persistence import save_completed_candle

logger = logging.getLogger(__name__)

SYMBOLS = [
    "NSE:SBIN-EQ",
    "NSE:NIFTY50-INDEX",
]


def start_fyers_websocket(app):
    client_id = os.getenv("FYERS_CLIENT_ID")
    access_token = os.getenv("FYERS_ACCESS_TOKEN")

    if not client_id or not access_token:
        raise RuntimeError("FYERS credentials are missing")

    websocket_token = f"{client_id}:{access_token}"

    # Track the most recent market update for each symbol.
    last_tick_at = {}

    def on_candle_completed(candle):
        try:
            with app.app_context():
                save_completed_candle(candle)

            logger.info(
                "Completed and persisted candle | %s | %s | "
                "O=%s H=%s L=%s C=%s V=%s",
                candle.symbol,
                candle.timestamp,
                candle.open,
                candle.high,
                candle.low,
                candle.close,
                candle.volume,
            )
        except Exception:
            logger.exception(
                "Failed to persist completed candle: %s",
                candle.symbol,
            )

    candle_builder = FiveMinuteCandleBuilder(
        on_candle=on_candle_completed
    )

    def on_connect():
        logger.info("Connected to FYERS WebSocket")

        try:
            socket.subscribe(
                symbols=SYMBOLS,
                data_type="SymbolUpdate",
            )

            logger.info("Subscription requested: %s", SYMBOLS)

            socket.keep_running()

        except Exception:
            logger.exception("Failed to subscribe to FYERS symbols")
            raise

    def on_message(message):
        if isinstance(message, list):
            for item in message:
                on_message(item)
            return

        if not isinstance(message, dict):
            logger.warning("Unexpected FYERS message: %s", message)
            return

        message_type = message.get("type")

        # Subscription acknowledgement.
        if message_type == "sub":
            if message.get("s") == "ok":
                logger.info(
                    "FYERS subscription successful: %s",
                    message.get("symbol"),
                )
            else:
                logger.error("FYERS subscription response: %s", message)
            return

        # Only equity and index market updates are processed.
        if message_type not in ("sf", "if"):
            logger.debug("FYERS event: %s", message)
            return

        symbol = message.get("symbol")

        if symbol:
            last_tick_at[symbol] = datetime.now(timezone.utc)

        try:
            candle_builder.process_message(message)
        except Exception:
            logger.exception(
                "Failed to process market update for %s",
                symbol,
            )

    def on_error(error):
        logger.error("FYERS WebSocket error: %s", error)

        if isinstance(error, dict) and error.get("code") == -99:
            logger.critical(
                "FYERS access token expired. "
                "Generate a new token and restart the WebSocket."
            )

    def on_close(message):
        logger.warning("FYERS WebSocket closed: %s", message)

        for symbol in SYMBOLS:
            last_tick = last_tick_at.get(symbol)

            if last_tick:
                logger.info(
                    "Last tick received for %s: %s",
                    symbol,
                    last_tick.isoformat(),
                )
            else:
                logger.warning(
                    "No market ticks received for %s",
                    symbol,
                )

    socket = data_ws.FyersDataSocket(
        access_token=websocket_token,
        log_path="",
        litemode=False,
        write_to_file=False,
        reconnect=True,
        reconnect_retry=10,
        on_connect=on_connect,
        on_message=on_message,
        on_error=on_error,
        on_close=on_close,
    )

    logger.info("Starting FYERS market data WebSocket")

    socket.connect()

    return socket
