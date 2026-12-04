
import logging

from apscheduler.schedulers.background import BackgroundScheduler

from app.extensions import db
from app.market_data.fyers_adapter import FyersAdapter
from app.market_data.fyers_stream import get_stream_symbols
from app.market_data.option_snapshot_persistence import (
    update_option_chain_snapshots,
)
from app.models import Instrument, OptionContract
from app.paper_trading.monitor import monitor_positions

logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler(timezone="Asia/Kolkata")


def _run_scheduled_monitor(app=None):
    if app is not None:
        with app.app_context():
            try:
                results = monitor_positions()

                if results:
                    logger.info(
                        "Scheduler executed monitor_positions: %d exit(s)",
                        len(results),
                    )

            except Exception:
                logger.exception(
                    "Error in scheduled monitor_positions"
                )
    else:
        monitor_positions()


def _run_option_chain_updates(app=None):
    """Fetch option chains and refresh OI/IV for selected underlyings."""

    if app is None:
        logger.error(
            "Cannot run option-chain updates without Flask app context"
        )
        return

    with app.app_context():
        try:
            adapter = FyersAdapter()

            # Use the same selected underlying universe as the WebSocket.
            # Index symbols are excluded because this job currently handles
            # stock option contracts.
            underlying_symbols = [
                symbol
                for symbol in get_stream_symbols()
                if symbol.endswith("-EQ")
            ]

            total_matched = 0
            total_updated = 0
            total_skipped = 0
            processed = 0
            failed = 0

            logger.info(
                "Starting option-chain OI/IV refresh for %d underlyings",
                len(underlying_symbols),
            )

            for underlying_symbol in underlying_symbols:
                try:
                    # Restrict the contract lookup to this underlying.
                    contracts = (
                        db.session.query(
                            OptionContract.symbol,
                            OptionContract.id,
                        )
                        .join(
                            Instrument,
                            OptionContract.underlying_instrument_id
                            == Instrument.id,
                        )
                        .filter(
                            Instrument.symbol == underlying_symbol,
                            OptionContract.tradable.is_(True),
                        )
                        .all()
                    )

                    if not contracts:
                        logger.debug(
                            "No tradable option contracts for %s",
                            underlying_symbol,
                        )
                        continue

                    symbol_to_contract_id = {
                        contract_symbol: contract_id
                        for contract_symbol, contract_id in contracts
                    }

                    response = adapter.fetch_option_chain(
                        underlying_symbol=underlying_symbol,
                        strike_count=10,
                    )

                    if response.get("s") != "ok":
                        error_message = str(response)

                        if (
                            "-360" in error_message
                            or "50 requests/minute" in error_message
                        ):
                            logger.error(
                                "FYERS rate limit reached. Stopping this "
                                "option-chain refresh cycle at %s.",
                                underlying_symbol,
                            )
                            break

                        failed += 1
                        logger.error(
                            "Option-chain API returned an error for %s: %s",
                            underlying_symbol,
                            error_message,
                        )
                        continue

                    processed += 1

                    result = update_option_chain_snapshots(
                        response,
                        symbol_to_contract_id,
                    )

                    total_matched += result["matched"]
                    total_updated += result["updated"]
                    total_skipped += result["skipped"]

                    logger.info(
                        "Option-chain refresh | underlying=%s | "
                        "matched=%d | updated=%d | skipped=%d",
                        underlying_symbol,
                        result["matched"],
                        result["updated"],
                        result["skipped"],
                    )

                except Exception as error:
                    db.session.rollback()

                    error_message = str(error)

                    if (
                        "-360" in error_message
                        or "50 requests/minute" in error_message
                    ):
                        logger.error(
                            "FYERS rate limit reached. Stopping this "
                            "option-chain refresh cycle at %s. "
                            "Remaining symbols will be retried "
                            "in the next cycle.",
                            underlying_symbol,
                        )
                        break

                    failed += 1

                    logger.exception(
                        "Option-chain refresh failed for %s",
                        underlying_symbol,
                    )

            logger.info(
                "Option-chain OI/IV refresh completed | "
                "processed=%d/%d | matched=%d | updated=%d | "
                "skipped=%d | failed=%d",
                processed,
                len(underlying_symbols),
                total_matched,
                total_updated,
                total_skipped,
                failed,
            )

        except Exception:
            db.session.rollback()
            logger.exception(
                "Option-chain OI/IV refresh job failed"
            )


def start_scheduler(app=None):
    if scheduler.running:
        return

    scheduler.add_job(
        func=_run_scheduled_monitor,
        args=[app],
        trigger="interval",
        minutes=5,
        id="paper_position_monitor",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    if app is not None:
        scheduler.add_job(
            func=_run_option_chain_updates,
            args=[app],
            trigger="interval",
            seconds=300,
            id="option_chain_oi_iv_refresh",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

    scheduler.start()

    logger.info("Background scheduler started")
