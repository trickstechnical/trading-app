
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


logger = logging.getLogger(__name__)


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

            except Exception:
                db.session.rollback()
                raise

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
        required=True,
        help="Underlying FYERS symbol, e.g. NSE:SBIN-EQ",
    )
    @click.option(
        "--expiry",
        "expiry_value",
        required=True,
        help="Option expiry date: YYYY-MM-DD",
    )
    @click.option(
        "--option-type",
        type=click.Choice(
            ["CE", "PE", "BOTH"],
            case_sensitive=False,
        ),
        default="BOTH",
        show_default=True,
        help="Option type to ingest.",
    )
    @click.option(
        "--limit",
        default=10,
        show_default=True,
        type=click.IntRange(min=1),
        help="Number of contracts per option type, selected closest to ATM.",
    )
    def ingest_option_candles(
        start_value,
        end_value,
        underlying_symbol,
        expiry_value,
        option_type,
        limit,
    ):
        try:
            start_date = date.fromisoformat(start_value)
            end_date = date.fromisoformat(end_value)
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

        for symbol, count in result.items():
            click.echo(f"{symbol}: processed {count} candles")

        click.echo(f"Total contracts processed: {len(result)}")
        click.echo("Option candle ingestion completed.")
