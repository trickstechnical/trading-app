
import logging
import os
import threading
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from fyers_apiv3.FyersWebsocket import data_ws

from app.extensions import db
from app.models import Candle, Instrument, OptionContract
from app.market_data.candle_builder import FiveMinuteCandleBuilder
from app.market_data.candle_persistence import save_completed_candle
from app.market_data.option_candle_persistence import (
    save_completed_option_candle,
)
from app.market_data.option_snapshot_persistence import (
    save_option_market_snapshot,
)

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")

BASE_SYMBOLS = [
    "NSE:SBIN-EQ",
    "NSE:NIFTY50-INDEX",
]

SIGNAL_SYMBOLS = set(BASE_SYMBOLS)

PREFERRED_SYMBOLS = [
    # Banks
    "NSE:HDFCBANK-EQ",
    "NSE:ICICIBANK-EQ",
    "NSE:AXISBANK-EQ",
    "NSE:KOTAKBANK-EQ",
    "NSE:BANKBARODA-EQ",
    "NSE:PNB-EQ",
    "NSE:CANBK-EQ",
    "NSE:INDUSINDBK-EQ",
    "NSE:FEDERALBNK-EQ",
    "NSE:IDFCFIRSTB-EQ",
    "NSE:UNIONBANK-EQ",
    "NSE:AUBANK-EQ",
    "NSE:BANDHANBNK-EQ",
    "NSE:YESBANK-EQ",
    "NSE:RBLBANK-EQ",

    # NBFCs and financial services
    "NSE:BAJFINANCE-EQ",
    "NSE:BAJAJFINSV-EQ",
    "NSE:SHRIRAMFIN-EQ",
    "NSE:CHOLAFIN-EQ",
    "NSE:MUTHOOTFIN-EQ",
    "NSE:MANAPPURAM-EQ",
    "NSE:JIOFIN-EQ",
    "NSE:PFC-EQ",
    "NSE:RECLTD-EQ",
    "NSE:IRFC-EQ",
    "NSE:HUDCO-EQ",
    "NSE:LICHSGFIN-EQ",
    "NSE:LTF-EQ",
    "NSE:ABCAPITAL-EQ",

    # Insurance
    "NSE:HDFCLIFE-EQ",
    "NSE:SBILIFE-EQ",
    "NSE:ICICIPRULI-EQ",

    # Other requested stocks
    "NSE:LODHA-EQ",
    "NSE:LAURUSLABS-EQ",
]

MAX_SYMBOL_SUBSCRIPTIONS = 100
OPTION_REFRESH_SECONDS = 60
UNSUBSCRIBE_ACK_TIMEOUT = 15
FYERS_DATA_CHANNEL = 11


def get_stream_symbols() -> list[str]:
    """Return prioritized F&O underlyings available in the contract master."""

    today = datetime.now(IST).date()

    eligible_symbols = {
        row[0]
        for row in (
            db.session.query(Instrument.symbol)
            .join(
                OptionContract,
                OptionContract.underlying_instrument_id == Instrument.id,
            )
            .filter(
                Instrument.instrument_type == "EQUITY",
                Instrument.tradable.is_(True),
                OptionContract.tradable.is_(True),
                OptionContract.expiry_date >= today,
            )
            .distinct()
            .all()
        )
    }

    selected_symbols = [
        symbol
        for symbol in PREFERRED_SYMBOLS
        if symbol in eligible_symbols
    ]

    stream_symbols = list(
        dict.fromkeys(BASE_SYMBOLS + selected_symbols)
    )

    if len(stream_symbols) > MAX_SYMBOL_SUBSCRIPTIONS:
        logger.warning(
            "Underlying subscriptions exceed limit; limiting to %d",
            MAX_SYMBOL_SUBSCRIPTIONS,
        )
        stream_symbols = stream_symbols[:MAX_SYMBOL_SUBSCRIPTIONS]

    logger.info(
        "Prepared %d underlying subscriptions. "
        "Eligible preferred stocks: %d",
        len(stream_symbols),
        len(selected_symbols),
    )

    logger.info("Underlying symbols: %s", stream_symbols)

    return stream_symbols


def get_atm_option_contracts(
    underlying_symbols: list[str],
    max_pairs: int,
) -> list[OptionContract]:
    """Select the nearest-expiry ATM CE/PE pair for each underlying."""

    today = datetime.now(IST).date()
    selected_contracts = []

    stock_symbols = [
        symbol
        for symbol in underlying_symbols
        if symbol.endswith("-EQ")
    ]

    for underlying_symbol in stock_symbols:
        if len(selected_contracts) // 2 >= max_pairs:
            break

        instrument = Instrument.query.filter_by(
            symbol=underlying_symbol
        ).first()

        if not instrument:
            logger.warning(
                "No instrument found for %s",
                underlying_symbol,
            )
            continue

        latest_candle = (
            Candle.query
            .filter_by(
                instrument_id=instrument.id,
                interval="5m",
            )
            .order_by(Candle.timestamp.desc())
            .first()
        )

        if not latest_candle or latest_candle.close <= 0:
            logger.info(
                "Skipping option selection for %s: "
                "no valid underlying candle",
                underlying_symbol,
            )
            continue

        underlying_price = Decimal(str(latest_candle.close))

        contracts = (
            OptionContract.query
            .filter(
                OptionContract.underlying_instrument_id == instrument.id,
                OptionContract.expiry_date >= today,
                OptionContract.tradable.is_(True),
                OptionContract.option_type.in_(["CE", "PE"]),
            )
            .order_by(OptionContract.expiry_date.asc())
            .all()
        )

        grouped_contracts = {}

        for contract in contracts:
            strike = Decimal(str(contract.strike_price))
            key = (contract.expiry_date, strike)

            grouped_contracts.setdefault(key, {})[
                contract.option_type
            ] = contract

        valid_pairs = [
            (expiry, strike, pair["CE"], pair["PE"])
            for (expiry, strike), pair in grouped_contracts.items()
            if "CE" in pair and "PE" in pair
        ]

        if not valid_pairs:
            logger.info(
                "No matching CE/PE strike found for %s",
                underlying_symbol,
            )
            continue

        nearest_expiry = min(
            pair[0] for pair in valid_pairs
        )

        expiry_pairs = [
            pair
            for pair in valid_pairs
            if pair[0] == nearest_expiry
        ]

        selected_pair = min(
            expiry_pairs,
            key=lambda pair: abs(pair[1] - underlying_price),
        )

        _, strike, ce_contract, pe_contract = selected_pair

        selected_contracts.extend([
            ce_contract,
            pe_contract,
        ])

        logger.info(
            "Selected option pair | %s | Expiry=%s | "
            "Strike=%s | CE=%s | PE=%s | Underlying=%s",
            underlying_symbol,
            nearest_expiry,
            strike,
            ce_contract.symbol,
            pe_contract.symbol,
            underlying_price,
        )

    logger.info(
        "Selected %d option contracts across %d underlyings",
        len(selected_contracts),
        len(selected_contracts) // 2,
    )

    return selected_contracts


def start_fyers_websocket(app):
    client_id = os.getenv("FYERS_CLIENT_ID")
    access_token = os.getenv("FYERS_ACCESS_TOKEN")

    if not client_id or not access_token:
        raise RuntimeError("FYERS credentials are missing")

    with app.app_context():
        underlying_symbols = get_stream_symbols()

        available_slots = max(
            0,
            MAX_SYMBOL_SUBSCRIPTIONS - len(underlying_symbols),
        )

        max_option_pairs = available_slots // 2

        initial_contracts = get_atm_option_contracts(
            underlying_symbols,
            max_option_pairs,
        )

        initial_option_symbols = [
            contract.symbol for contract in initial_contracts
        ]

        option_contract_ids = {
            contract.symbol: contract.id
            for contract in initial_contracts
        }

    all_stream_symbols = list(
        dict.fromkeys(
            underlying_symbols + initial_option_symbols
        )
    )

    if len(all_stream_symbols) > MAX_SYMBOL_SUBSCRIPTIONS:
        raise RuntimeError(
            f"FYERS subscription limit exceeded: "
            f"{len(all_stream_symbols)} symbols"
        )

    logger.info(
        "Initial WebSocket subscriptions | "
        "Underlying=%d | Options=%d | Total=%d",
        len(underlying_symbols),
        len(initial_option_symbols),
        len(all_stream_symbols),
    )

    websocket_token = f"{client_id}:{access_token}"

    last_tick_at = {}
    last_snapshot_saved_at = {}

    # Application-owned subscription state.
    state_lock = threading.RLock()
    subscription_lock = threading.Lock()
    unsubscribe_ack_event = threading.Event()
    stop_refresh_event = threading.Event()

    desired_symbols = set(all_stream_symbols)
    active_symbols = set()

    option_symbol_set = set(initial_option_symbols)

    def on_underlying_candle_completed(candle):
        try:
            with app.app_context():
                save_completed_candle(
                    candle,
                    generate_signal=candle.symbol in SIGNAL_SYMBOLS,
                )

            logger.info(
                "Completed underlying candle | %s | %s | "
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
                "Failed to persist underlying candle: %s",
                candle.symbol,
            )

    def on_option_candle_completed(candle):
        with state_lock:
            contract_id = option_contract_ids.get(candle.symbol)

        if contract_id is None:
            logger.error(
                "No option contract ID found for %s",
                candle.symbol,
            )
            return

        try:
            with app.app_context():
                save_completed_option_candle(
                    candle,
                    option_contract_id=contract_id,
                )

            logger.info(
                "Completed option candle | %s | %s | "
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
                "Failed to persist option candle: %s",
                candle.symbol,
            )

    underlying_candle_builder = FiveMinuteCandleBuilder(
        on_candle=on_underlying_candle_completed
    )

    option_candle_builder = FiveMinuteCandleBuilder(
        on_candle=on_option_candle_completed
    )

    def repair_sdk_channel_bookkeeping(socket, added_tokens=None):
        """
        Preserve previously subscribed HSM tokens when the SDK's
        subscribe() method overwrites scrips_count for the channel.
        """

        existing_tokens = set(
            socket.scrips_count.get(FYERS_DATA_CHANNEL, [])
        )

        if added_tokens:
            existing_tokens.update(added_tokens)

        socket.scrips_count[FYERS_DATA_CHANNEL] = list(
            existing_tokens
        )

    def on_connect():
        logger.info("Connected to FYERS WebSocket")

        try:
            with subscription_lock:
                with state_lock:
                    symbols_to_subscribe = list(desired_symbols)

                socket.subscribe(
                    symbols=symbols_to_subscribe,
                    data_type="SymbolUpdate",
                )

                # Initial subscription and reconnect subscription.
                # The SDK clears scrips_per_channel on reconnect.
                with state_lock:
                    active_symbols.clear()
                    active_symbols.update(symbols_to_subscribe)

                logger.info(
                    "Subscription requested | Total=%d | "
                    "Underlying=%d | Options=%d",
                    len(symbols_to_subscribe),
                    len(underlying_symbols),
                    len(symbols_to_subscribe) - len(underlying_symbols),
                )

            socket.keep_running()

        except Exception:
            logger.exception(
                "Failed to subscribe to FYERS symbols"
            )
            raise

    def on_message(message):
        if isinstance(message, list):
            for item in message:
                on_message(item)
            return

        if not isinstance(message, dict):
            logger.warning(
                "Unexpected FYERS message: %s",
                message,
            )
            return

        message_type = message.get("type")

        if message_type == "sub":
            if message.get("s") == "ok":
                logger.info(
                    "FYERS subscription successful: %s",
                    message.get("symbol"),
                )
            else:
                logger.error(
                    "FYERS subscription response: %s",
                    message,
                )
            return

        if message_type == "unsub":
            if message.get("s") == "ok":
                logger.info(
                    "FYERS unsubscription acknowledged"
                )
                unsubscribe_ack_event.set()
            else:
                logger.error(
                    "FYERS unsubscription failed: %s",
                    message,
                )
            return

        if message_type not in ("sf", "if"):
            logger.debug("FYERS event: %s", message)
            return

        symbol = message.get("symbol")

        if not symbol:
            logger.debug(
                "Market update without symbol: %s",
                message,
            )
            return

        last_tick_at[symbol] = datetime.now(IST)

        with state_lock:
            is_option = symbol in option_symbol_set
            contract_id = option_contract_ids.get(symbol)

        if is_option:
            if contract_id is not None:
                try:
                    with app.app_context():
                        save_option_market_snapshot(
                            message=message,
                            option_contract_id=contract_id,
                            last_saved_at=last_snapshot_saved_at,
                        )
                except Exception:
                    logger.exception(
                        "Failed to persist option snapshot: %s",
                        symbol,
                    )

            try:
                option_candle_builder.process_message(message)
            except Exception:
                logger.exception(
                    "Failed to process option market update: %s",
                    symbol,
                )

        else:
            try:
                underlying_candle_builder.process_message(message)
            except Exception:
                logger.exception(
                    "Failed to process underlying market update: %s",
                    symbol,
                )

    def on_error(error):
        logger.error(
            "FYERS WebSocket error: %s",
            error,
        )

        if isinstance(error, dict) and error.get("code") == -99:
            logger.critical(
                "FYERS access token expired. "
                "Generate a new token and restart the WebSocket."
            )

    def on_close(message):
        logger.warning(
            "FYERS WebSocket closed: %s",
            message,
        )

        for symbol in list(desired_symbols):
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

    def refresh_option_subscriptions():
        """
        Recalculate ATM pairs and reconcile the live option subscriptions.

        Unsubscribe old contracts first, wait for the SDK acknowledgement,
        and then subscribe to replacement contracts.
        """

        with app.app_context():
            new_contracts = get_atm_option_contracts(
                underlying_symbols,
                max_option_pairs,
            )

        # Do not remove existing options because of a temporary
        # missing-data or contract-selection problem.
        if not new_contracts:
            logger.warning(
                "Option refresh returned no contracts. "
                "Keeping existing subscriptions."
            )
            return

        new_contract_ids = {
            contract.symbol: contract.id
            for contract in new_contracts
        }

        new_option_symbols = set(new_contract_ids)

        new_desired_symbols = (
            set(underlying_symbols) | new_option_symbols
        )

        if len(new_desired_symbols) > MAX_SYMBOL_SUBSCRIPTIONS:
            logger.error(
                "Dynamic subscription limit exceeded: %d",
                len(new_desired_symbols),
            )
            return

        with subscription_lock:
            if not socket.is_connected():
                logger.warning(
                    "Skipping option refresh: WebSocket is disconnected"
                )
                return

            with state_lock:
                removed_symbols = (
                    active_symbols - new_desired_symbols
                )

                added_symbols = (
                    new_desired_symbols - active_symbols
                )

                logger.info(
                    "Option subscription additions: %s",
                    sorted(added_symbols),
                )

                logger.info(
                    "Option subscription removals: %s",
                    sorted(removed_symbols),
                )

            if not removed_symbols and not added_symbols:
                logger.debug(
                    "Option subscriptions unchanged"
                )
                return

            logger.info(
                "Dynamic subscription changes | Add=%d | Remove=%d",
                len(added_symbols),
                len(removed_symbols),
            )

            # Remove old option contracts first.
            if removed_symbols:
                unsubscribe_ack_event.clear()

                try:
                    socket.unsubscribe(
                        symbols=sorted(removed_symbols),
                        data_type="SymbolUpdate",
                    )

                    if not unsubscribe_ack_event.wait(
                        timeout=UNSUBSCRIBE_ACK_TIMEOUT
                    ):
                        logger.error(
                            "Unsubscribe acknowledgement timed out. "
                            "Skipping new subscriptions."
                        )
                        return

                    # The SDK removes tokens from scrips_per_channel
                    # in its unsubscribe acknowledgement handler.
                    removed_tokens = set(socket.unsub_symbol)

                    current_tokens = set(
                        socket.scrips_count.get(
                            FYERS_DATA_CHANNEL,
                            [],
                        )
                    )

                    socket.scrips_count[FYERS_DATA_CHANNEL] = list(
                        current_tokens - removed_tokens
                    )

                    with state_lock:
                        active_symbols.difference_update(
                            removed_symbols
                        )

                        for symbol in removed_symbols:
                            option_contract_ids.pop(symbol, None)
                            option_symbol_set.discard(symbol)

                    logger.info(
                        "Unsubscribed %d old option contracts",
                        len(removed_symbols),
                    )

                except Exception:
                    logger.exception(
                        "Failed to unsubscribe old option contracts"
                    )
                    return

            # Add replacement option contracts.
            if added_symbols:
                try:
                    with state_lock:
                        for symbol in added_symbols:
                            if symbol in new_contract_ids:
                                option_contract_ids[symbol] = (
                                    new_contract_ids[symbol]
                                )
                                option_symbol_set.add(symbol)

                    previous_tokens = set(
                        socket.scrips_count.get(
                            FYERS_DATA_CHANNEL,
                            [],
                        )
                    )

                    socket.subscribe(
                        symbols=sorted(added_symbols),
                        data_type="SymbolUpdate",
                    )

                    new_tokens = set(
                        socket.channel_symbol.keys()
                    )

                    repair_sdk_channel_bookkeeping(
                        socket,
                        previous_tokens | new_tokens,
                    )

                    with state_lock:
                        active_symbols.update(added_symbols)

                    logger.info(
                        "Subscribed to %d new option contracts",
                        len(added_symbols),
                    )

                except Exception:
                    logger.exception(
                        "Failed to subscribe to replacement contracts"
                    )
                    return

            with state_lock:
                desired_symbols.clear()
                desired_symbols.update(new_desired_symbols)

                # Keep mappings synchronized with the latest selection.
                for symbol, contract_id in new_contract_ids.items():
                    option_contract_ids[symbol] = contract_id
                    option_symbol_set.add(symbol)

            logger.info(
                "Dynamic option refresh completed | "
                "Underlying=%d | Options=%d | Total=%d",
                len(underlying_symbols),
                len(new_option_symbols),
                len(new_desired_symbols),
            )

    def option_subscription_refresh_loop():
        logger.info(
            "Dynamic option subscription manager started | "
            "Refresh interval=%d seconds",
            OPTION_REFRESH_SECONDS,
        )

        while not stop_refresh_event.wait(OPTION_REFRESH_SECONDS):
            try:
                refresh_option_subscriptions()
            except Exception:
                logger.exception(
                    "Unexpected error in option subscription manager"
                )

    logger.info(
        "Starting FYERS WebSocket with %d total subscriptions",
        len(all_stream_symbols),
    )

    socket.connect()

    refresh_thread = threading.Thread(
        target=option_subscription_refresh_loop,
        name="fyers-option-subscription-manager",
        daemon=True,
    )
    refresh_thread.start()

    return socket
