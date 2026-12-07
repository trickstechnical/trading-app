
import click
import logging

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func

from app.extensions import db
from app.market_data.fyers_adapter import (
    FyersAdapter,
    NoHistoricalDataError,
)
from app.market_data.symbols import INSTRUMENTS
from app.market_data.validation import validate_candles
from app.models import Candle, Instrument, OptionContract, OptionCandle
from app.market_data.fyers_stream import PREFERRED_SYMBOLS


logger = logging.getLogger(__name__)

def normalize_underlying_symbol(symbol):
    ticker = symbol.rsplit(":", 1)[-1]
    return ticker.removesuffix("-EQ").upper()

def get_or_create_instrument(config):
    instrument = Instrument.query.filter_by(symbol=config.symbol).first()

    if instrument is None:
        instrument = Instrument(
            symbol=config.symbol,
            name=config.name,
            exchange=config.exchange,
            instrument_type=config.instrument_type,
            tradable=config.tradable,
        )
        db.session.add(instrument)
        db.session.flush()

    return instrument


def get_fo_stock_underlyings():
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()

    instruments = (
        db.session.query(Instrument)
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
        .order_by(Instrument.symbol)
        .all()
    )

    return instruments

def get_nearest_option_expiry(underlying_symbol, as_of_date):
    expiry = (
        db.session.query(OptionContract.expiry_date)
        .join(
            Instrument,
            OptionContract.underlying_instrument_id == Instrument.id,
        )
        .filter(
            Instrument.symbol == underlying_symbol,
            OptionContract.tradable.is_(True),
            OptionContract.expiry_date >= as_of_date,
        )
        .distinct()
        .order_by(OptionContract.expiry_date.asc())
        .first()
    )

    if expiry is None:
        raise ValueError(
            f"No eligible option expiry found for {underlying_symbol} "
            f"on or after {as_of_date}."
        )

    return expiry[0]

def save_candles(instrument, candles, interval="5m"):
    processed = 0

    for item in candles:
        row = Candle.query.filter_by(
            instrument_id=instrument.id,
            timestamp=item["timestamp"],
            interval=interval,
        ).first()

        fields = {
            key: item[key]
            for key in ("open", "high", "low", "close", "volume")
        }

        if row is None:
            db.session.add(
                Candle(
                    instrument_id=instrument.id,
                    timestamp=item["timestamp"],
                    interval=interval,
                    **fields,
                )
            )
        else:
            for key, value in fields.items():
                setattr(row, key, value)

        processed += 1

    return processed


def save_option_candles(option_contract, candles, interval="5m"):
    processed = 0

    for item in candles:
        row = OptionCandle.query.filter_by(
            option_contract_id=option_contract.id,
            timestamp=item["timestamp"],
            interval=interval,
        ).first()

        fields = {
            key: item[key]
            for key in ("open", "high", "low", "close", "volume")
        }

        if row is None:
            db.session.add(
                OptionCandle(
                    option_contract_id=option_contract.id,
                    timestamp=item["timestamp"],
                    interval=interval,
                    **fields,
                )
            )
        else:
            for key, value in fields.items():
                setattr(row, key, value)

        processed += 1

    return processed


def ingest_historical_candles(
    start_date: date,
    end_date: date,
    instrument_keys=None,
    adapter=None,
    all_fo_stocks=False,
):
    if end_date < start_date:
        raise ValueError("end_date must be on or after start_date")

    adapter = adapter or FyersAdapter()
    results = {}

    if all_fo_stocks:
        instruments = get_fo_stock_underlyings()

        if not instruments:
            raise ValueError("No active F&O stock underlyings found.")

        selected_instruments = [
            (instrument.symbol, instrument)
            for instrument in instruments
        ]
    else:
        keys = instrument_keys or list(INSTRUMENTS)
        selected_instruments = []

        for key in keys:
            config = INSTRUMENTS.get(key.upper())

            if config is None:
                raise ValueError(f"Unsupported instrument: {key}")

            instrument = get_or_create_instrument(config)
            selected_instruments.append((key.upper(), instrument))

    for key, instrument in selected_instruments:
        try:
            raw = adapter.fetch_candles(
                instrument.symbol,
                start_date,
                end_date,
                "5",
            )

            candles = validate_candles(
                raw,
                symbol=instrument.symbol,
            )

            results[key] = save_candles(instrument, candles)

            db.session.commit()

        except Exception:
            db.session.rollback()
            raise

    return results


def ingest_preferred_underlying_candles(
    start_date,
    end_date,
    adapter=None,
):
    if end_date < start_date:
        raise ValueError("end_date must be on or after start_date")

    adapter = adapter or FyersAdapter()

    preferred_symbols = {
        normalize_underlying_symbol(symbol)
        for symbol in PREFERRED_SYMBOLS
    }

    all_underlyings = get_fo_stock_underlyings()

    instruments = [
        instrument
        for instrument in all_underlyings
        if normalize_underlying_symbol(instrument.symbol)
        in preferred_symbols
    ]

    if not instruments:
        raise ValueError("No preferred F&O underlyings found.")

    results = {}
    no_data = []
    failed = []

    click.echo(
        f"Starting preferred underlying ingestion: "
        f"{len(instruments)} stocks"
    )

    for index, instrument in enumerate(instruments, start=1):
        symbol = instrument.symbol

        click.echo(
            f"\n[{index}/{len(instruments)}] Processing {symbol}"
        )

        try:
            raw = adapter.fetch_candles(
                symbol,
                start_date,
                end_date,
                "5",
            )

            candles = validate_candles(
                raw,
                symbol=symbol,
            )

            if not candles:
                db.session.rollback()
                no_data.append(symbol)
                click.echo("No valid candles returned.")
                continue

            processed = save_candles(instrument, candles)
            db.session.commit()

            results[symbol] = processed

            click.echo(
                f"Saved/updated {processed} candles."
            )

        except Exception as exc:
            db.session.rollback()
            failed.append(symbol)

            logger.exception(
                "Preferred underlying ingestion failed for %s",
                symbol,
            )

            click.echo(f"Failed: {exc}")

    click.echo("\nPreferred underlying ingestion summary:")
    click.echo(f"Successful: {len(results)}")
    click.echo(f"No data: {len(no_data)}")
    click.echo(f"Failed: {len(failed)}")

    if no_data:
        click.echo("No-data symbols:")
        for symbol in no_data:
            click.echo(f"  {symbol}")

    if failed:
        click.echo("Failed symbols:")
        for symbol in failed:
            click.echo(f"  {symbol}")

    return results

def get_underlying_price(underlying_symbol, end_date):
    instrument = Instrument.query.filter_by(
        symbol=underlying_symbol
    ).first()

    if instrument is None:
        raise ValueError(
            f"Underlying instrument not found: {underlying_symbol}"
        )

    # Include the complete requested end date in IST.
    end_boundary = datetime.combine(
        end_date + timedelta(days=1),
        time.min,
        tzinfo=ZoneInfo("Asia/Kolkata"),
    )

    latest_candle = (
        Candle.query
        .filter(
            Candle.instrument_id == instrument.id,
            Candle.interval == "5m",
            Candle.timestamp < end_boundary,
        )
        .order_by(Candle.timestamp.desc())
        .first()
    )

    if latest_candle is None:
        raise ValueError(
            f"No underlying 5-minute candles found for "
            f"{underlying_symbol} on or before {end_date}."
        )

    return Decimal(str(latest_candle.close))


def get_option_contracts(
    underlying_symbol,
    expiry_date,
    option_type,
    underlying_price,
    limit,
):
    if option_type not in ("CE", "PE"):
        raise ValueError("option_type must be CE or PE")

    contracts = (
        db.session.query(OptionContract)
        .join(
            Instrument,
            OptionContract.underlying_instrument_id == Instrument.id,
        )
        .filter(
            Instrument.symbol == underlying_symbol,
            OptionContract.expiry_date == expiry_date,
            OptionContract.option_type == option_type,
            OptionContract.tradable.is_(True),
        )
        .order_by(
            func.abs(
                OptionContract.strike_price - underlying_price
            ).asc(),
            OptionContract.strike_price.asc(),
        )
        .limit(limit)
        .all()
    )

    return contracts


def ingest_historical_option_candles(
    start_date,
    end_date,
    underlying_symbol,
    expiry_date,
    option_type="BOTH",
    limit=10,
    adapter=None,
    continue_on_error=False,
):
    if end_date < start_date:
        raise ValueError("end_date must be on or after start_date")

    if limit < 1:
        raise ValueError("limit must be greater than zero")

    if expiry_date < start_date:
        raise ValueError(
            "Option expiry must be on or after the historical start date."
        )

    if option_type not in ("CE", "PE", "BOTH"):
        raise ValueError("option_type must be CE, PE or BOTH")

    adapter = adapter or FyersAdapter()

    # Get the underlying's latest closing price on or before end_date.
    underlying_price = get_underlying_price(
        underlying_symbol,
        end_date,
    )

    click.echo(
        f"Underlying: {underlying_symbol} | "
        f"Reference price: {underlying_price}"
    )

    option_types = (
        ("CE", "PE")
        if option_type == "BOTH"
        else (option_type,)
    )

    results = {}
    skipped = []

    for current_type in option_types:
        contracts = get_option_contracts(
            underlying_symbol=underlying_symbol,
            expiry_date=expiry_date,
            option_type=current_type,
            underlying_price=underlying_price,
            limit=limit,
        )

        if not contracts:
            logger.warning(
                "No %s contracts found for %s expiry %s",
                current_type,
                underlying_symbol,
                expiry_date,
            )
            continue

        click.echo(
            f"\nSelected {len(contracts)} {current_type} contracts:"
        )

        for contract in contracts:
            click.echo(
                f"  {contract.symbol} | Strike: {contract.strike_price}"
            )

        for contract in contracts:
            try:
                raw = adapter.fetch_candles(
                    contract.symbol,
                    start_date,
                    end_date,
                    "5",
                )

                candles = validate_candles(
                    raw,
                    symbol=contract.symbol,
                )

                if not candles:
                    skipped.append(contract.symbol)
                    results[contract.symbol] = 0

                    logger.warning(
                        "No valid candles returned for %s. Skipping.",
                        contract.symbol,
                    )
                    continue

                processed = save_option_candles(
                    contract,
                    candles,
                )

                results[contract.symbol] = processed

                # Commit each contract independently.
                db.session.commit()

            except NoHistoricalDataError:
                db.session.rollback()

                skipped.append(contract.symbol)
                results[contract.symbol] = 0

                logger.warning(
                    "FYERS returned no_data for %s. Skipping.",
                    contract.symbol,
                )

            except Exception as exc:
                db.session.rollback()

                if not continue_on_error:
                    raise

                skipped.append(contract.symbol)
                results[contract.symbol] = 0

                logger.exception(
                    "Historical ingestion failed for %s. "
                    "Continuing with the next contract.",
                    contract.symbol,
                )

    click.echo("\nOption ingestion summary:")
    click.echo(f"Contracts processed: {len(results)}")
    click.echo(
        f"Contracts skipped due to no data: {len(skipped)}"
    )

    if skipped:
        click.echo("Skipped contracts:")
        for symbol in skipped:
            click.echo(f"  {symbol}")

    return results

def ingest_historical_option_candles_for_all_fo_stocks(
    start_date,
    end_date,
    limit=10,
    adapter=None,
):
    if end_date < start_date:
        raise ValueError("end_date must be on or after start_date")

    if limit < 1:
        raise ValueError("limit must be greater than zero")

    adapter = adapter or FyersAdapter()
    all_underlyings = get_fo_stock_underlyings()

    preferred_symbols = {
        normalize_underlying_symbol(symbol)
        for symbol in PREFERRED_SYMBOLS
    }

    underlyings = [
        instrument
        for instrument in all_underlyings
        if normalize_underlying_symbol(instrument.symbol)
        in preferred_symbols
    ]

    if not underlyings:
        raise ValueError(
            "No preferred F&O underlyings found in the contract master."
        )

    click.echo(
        f"Selected {len(underlyings)} preferred F&O underlyings "
        f"out of {len(all_underlyings)} available."
    )

    all_results = {}
    failed_underlyings = []

    click.echo(
        f"Starting batch option ingestion for {len(underlyings)} underlyings"
    )

    for index, instrument in enumerate(underlyings, start=1):
        symbol = instrument.symbol

        click.echo(
            f"\n[{index}/{len(underlyings)}] Processing {symbol}"
        )

        try:
            expiry_date = get_nearest_option_expiry(
                symbol,
                end_date,
            )

            click.echo(f"Selected nearest expiry: {expiry_date}")

            results = ingest_historical_option_candles(
                start_date=start_date,
                end_date=end_date,
                underlying_symbol=symbol,
                expiry_date=expiry_date,
                option_type="BOTH",
                limit=limit,
                adapter=adapter,
                continue_on_error=True,
            )

            all_results.update(results)

        except Exception as exc:
            db.session.rollback()
            failed_underlyings.append(symbol)

            logger.exception(
                "Batch ingestion failed for underlying %s",
                symbol,
            )

            click.echo(f"Failed underlying: {symbol} | {exc}")

    click.echo("\n========== BATCH INGESTION SUMMARY ==========")
    click.echo(f"Underlyings selected: {len(underlyings)}")
    click.echo(
        f"Contracts attempted: {len(all_results)}"
    )
    click.echo(
        f"Contracts with saved candles: "
        f"{sum(1 for count in all_results.values() if count > 0)}"
    )
    click.echo(
        f"Contracts without saved candles: "
        f"{sum(1 for count in all_results.values() if count == 0)}"
    )
    click.echo(
        f"Failed underlyings: {len(failed_underlyings)}"
    )

    if failed_underlyings:
        click.echo("Failed underlying symbols:")
        for symbol in failed_underlyings:
            click.echo(f"  {symbol}")

    return all_results

def register_ingestion_command(app):

    @app.cli.command("ingest-candles")
    @click.option(
        "--start",
        "start_value",
        required=True,
        help="YYYY-MM-DD",
    )
    @click.option(
        "--end",
        "end_value",
        required=True,
        help="YYYY-MM-DD",
    )
    @click.option(
        "--instruments",
        default="SBIN,NIFTY50",
        show_default=True,
        help="Comma-separated static instrument keys.",
    )
    @click.option(
        "--all-fo-stocks",
        is_flag=True,
        help="Ingest all active F&O stock underlyings.",
    )
    def ingest_candles(
        start_value,
        end_value,
        instruments,
        all_fo_stocks,
    ):
        try:
            start_date = date.fromisoformat(start_value)
            end_date = date.fromisoformat(end_value)

            if end_date < start_date:
                raise ValueError("--end must be on or after --start")

            instrument_keys = [
                part.strip().upper()
                for part in instruments.split(",")
                if part.strip()
            ]

            result = ingest_historical_candles(
                start_date,
                end_date,
                instrument_keys=instrument_keys,
                all_fo_stocks=all_fo_stocks,
            )

        except Exception as exc:
            db.session.rollback()
            raise click.ClickException(str(exc)) from exc

        for symbol, count in result.items():
            click.echo(f"{symbol}: processed {count} candles")

        click.echo(f"Total instruments processed: {len(result)}")
        click.echo("Ingestion completed.")

    
    @app.cli.command("ingest-preferred-underlyings")
    @click.option(
        "--start",
        "start_value",
        required=True,
        help="Historical start date: YYYY-MM-DD",
    )
    @click.option(
        "--end",
        "end_value",
        required=True,
        help="Historical end date: YYYY-MM-DD",
    )
    def ingest_preferred_underlyings(start_value, end_value):
        try:
            start_date = date.fromisoformat(start_value)
            end_date = date.fromisoformat(end_value)

            if end_date < start_date:
                raise ValueError(
                    "--end must be on or after --start"
                )

            result = ingest_preferred_underlying_candles(
                start_date,
                end_date,
            )

        except Exception as exc:
            db.session.rollback()
            raise click.ClickException(str(exc)) from exc

        click.echo(
            f"\nTotal successful underlyings: {len(result)}"
        )
    
    @app.cli.command("ingest-option-candles")
    @click.option(
        "--start",
        "start_value",
        required=True,
        help="Historical start date: YYYY-MM-DD",
    )
    @click.option(
        "--end",
        "end_value",
        required=True,
        help="Historical end date: YYYY-MM-DD",
    )
    @click.option(
        "--underlying",
        "underlying_symbol",
        required=False,
        help="Single underlying FYERS symbol, e.g. NSE:SBIN-EQ",
    )
    @click.option(
        "--expiry",
        "expiry_value",
        required=False,
        help="Expiry date: YYYY-MM-DD. Required for single-underlying mode.",
    )
    @click.option(
        "--all-fo-stocks",
        is_flag=True,
        help="Ingest options for all active F&O stock underlyings.",
    )
    @click.option(
        "--option-type",
        type=click.Choice(
            ["CE", "PE", "BOTH"],
            case_sensitive=False,
        ),
        default="BOTH",
        show_default=True,
        help="Option type to ingest in single-underlying mode.",
    )
    @click.option(
        "--limit",
        default=10,
        show_default=True,
        type=click.IntRange(min=1),
        help="Number of contracts per option type, closest to ATM.",
    )
    def ingest_option_candles(
        start_value,
        end_value,
        underlying_symbol,
        expiry_value,
        all_fo_stocks,
        option_type,
        limit,
    ):
        try:
            start_date = date.fromisoformat(start_value)
            end_date = date.fromisoformat(end_value)

            if end_date < start_date:
                raise ValueError("--end must be on or after --start")

            if all_fo_stocks:
                if underlying_symbol or expiry_value:
                    raise ValueError(
                        "Do not use --underlying or --expiry with "
                        "--all-fo-stocks."
                    )

                if option_type.upper() != "BOTH":
                    raise ValueError(
                        "Batch mode currently supports both CE and PE."
                    )

                result = ingest_historical_option_candles_for_all_fo_stocks(
                    start_date=start_date,
                    end_date=end_date,
                    limit=limit,
                )

            else:
                if not underlying_symbol or not expiry_value:
                    raise ValueError(
                        "Provide both --underlying and --expiry, "
                        "or use --all-fo-stocks."
                    )

                expiry_date = date.fromisoformat(expiry_value)

                result = ingest_historical_option_candles(
                    start_date=start_date,
                    end_date=end_date,
                    underlying_symbol=underlying_symbol,
                    expiry_date=expiry_date,
                    option_type=option_type.upper(),
                    limit=limit,
                )

        except Exception as exc:
            db.session.rollback()
            raise click.ClickException(str(exc)) from exc

        click.echo("\nOption candle ingestion completed.")
        click.echo(f"Total contracts: {len(result)}")
        click.echo(
            f"Contracts with saved candles: "
            f"{sum(1 for count in result.values() if count > 0)}"
        )