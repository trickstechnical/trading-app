
import json
import logging
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.request import Request, urlopen

from app.extensions import db
from app.models import Instrument, OptionContract

logger = logging.getLogger(__name__)

NSE_CM_URL = (
    "https://public.fyers.in/sym_details/NSE_CM_sym_master.json"
)

NSE_FO_URL = (
    "https://public.fyers.in/sym_details/NSE_FO_sym_master.json"
)


def download_master(url: str) -> dict:
    request = Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"},
    )

    try:
        with urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(
            f"Unable to download FYERS master: {url}"
        ) from exc

    if not isinstance(data, dict) or not data:
        raise ValueError(f"Invalid or empty FYERS master: {url}")

    return data


def parse_expiry(value) -> date:
    if value is None or value == "":
        raise ValueError("Missing expiry date")

    if isinstance(value, (int, float)):
        timestamp = int(value)
    else:
        text = str(value).strip()

        if text.isdigit():
            timestamp = int(text)
        else:
            return date.fromisoformat(text[:10])

    # Interpret the expiry timestamp in exchange-local time.
    from zoneinfo import ZoneInfo

    return datetime.fromtimestamp(
        timestamp,
        tz=ZoneInfo("Asia/Kolkata"),
    ).date()


def decimal_value(value, field_name: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(
            f"Invalid {field_name}: {value}"
        ) from exc

    if not result.is_finite() or result <= 0:
        raise ValueError(f"Invalid {field_name}: {value}")

    return result


def build_underlying_lookup(cm_master: dict) -> dict:
    """
    Build a lookup of NSE equity symbols.

    Index instruments are intentionally excluded.
    """

    lookup = {}

    for ticker, record in cm_master.items():
        if not isinstance(record, dict):
            continue

        symbol = record.get("symTicker") or ticker

        if not symbol.startswith("NSE:"):
            continue

        # Stock F&O underlyings should resolve to NSE equity symbols.
        series = str(record.get("exSeries") or "").upper()

        if series != "EQ" and not symbol.endswith("-EQ"):
            continue

        underlying_name = record.get("exSymbol")

        if not underlying_name:
            continue

        lookup[underlying_name.strip().upper()] = {
            "symbol": symbol,
            "name": (
                record.get("exSymName")
                or record.get("symDetails")
                or underlying_name
            ),
            "tradable": str(record.get("tradeStatus", 1)) == "1",
        }

    return lookup


def get_or_create_underlying(details: dict) -> Instrument:
    instrument = Instrument.query.filter_by(
        symbol=details["symbol"]
    ).first()

    if instrument is None:
        instrument = Instrument(
            symbol=details["symbol"],
            name=details["name"],
            exchange="NSE",
            instrument_type="EQUITY",
            tradable=details["tradable"],
        )
        db.session.add(instrument)
        db.session.flush()
    else:
        instrument.name = details["name"]
        instrument.tradable = details["tradable"]

    return instrument


def import_option_contracts(
    cm_master: dict,
    fo_master: dict,
    dry_run: bool = False,
) -> dict:
    underlying_lookup = build_underlying_lookup(cm_master)

    today = date.today()

    stats = {
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "underlyings_created": 0,
    }

    try:
        for ticker, record in fo_master.items():
            if not isinstance(record, dict):
                stats["skipped"] += 1
                continue

            option_type = str(
                record.get("optType") or ""
            ).upper()

            # Ignore futures and all non-option instruments.
            if option_type not in ("CE", "PE"):
                continue

            underlying_symbol = str(
                record.get("underSym") or ""
            ).strip().upper()

            underlying_details = underlying_lookup.get(
                underlying_symbol
            )

            # Ignore index options and unresolved underlyings.
            if underlying_details is None:
                stats["skipped"] += 1
                continue

            try:
                symbol = record.get("symTicker") or ticker

                if not symbol.startswith("NSE:"):
                    stats["skipped"] += 1
                    continue

                expiry_date = parse_expiry(
                    record.get("expiryDate")
                )

                strike_price = decimal_value(
                    record.get("strikePrice"),
                    "strike price",
                )

                tick_size = decimal_value(
                    record.get("tickSize"),
                    "tick size",
                )

                lot_size = int(record.get("minLotSize"))

                if lot_size <= 0:
                    raise ValueError("Invalid lot size")

                active = (
                    str(record.get("tradeStatus", 1)) == "1"
                    and expiry_date >= today
                )

            except (ValueError, TypeError) as exc:
                logger.warning(
                    "Skipping invalid contract %s: %s",
                    ticker,
                    exc,
                )
                stats["skipped"] += 1
                continue

            if dry_run:
                stats["created"] += 1
                continue

            underlying = get_or_create_underlying(
                underlying_details
            )

            existing = OptionContract.query.filter_by(
                symbol=symbol
            ).first()

            if existing is None:
                existing = OptionContract(
                    symbol=symbol,
                    underlying_instrument_id=underlying.id,
                    exchange="NSE",
                    expiry_date=expiry_date,
                    strike_price=strike_price,
                    option_type=option_type,
                    lot_size=lot_size,
                    tick_size=tick_size,
                    tradable=active,
                )

                db.session.add(existing)
                stats["created"] += 1

            else:
                existing.underlying_instrument_id = underlying.id
                existing.expiry_date = expiry_date
                existing.strike_price = strike_price
                existing.option_type = option_type
                existing.lot_size = lot_size
                existing.tick_size = tick_size
                existing.tradable = active

                stats["updated"] += 1

        if not dry_run:
            # Mark previously imported expired contracts inactive.
            OptionContract.query.filter(
                OptionContract.expiry_date < today
            ).update(
                {"tradable": False},
                synchronize_session=False,
            )

            db.session.commit()

    except Exception:
        db.session.rollback()
        raise

    return stats


def sync_fyers_option_contracts(dry_run: bool = False) -> dict:
    logger.info("Downloading FYERS NSE symbol masters")

    cm_master = download_master(NSE_CM_URL)
    fo_master = download_master(NSE_FO_URL)

    return import_option_contracts(
        cm_master=cm_master,
        fo_master=fo_master,
        dry_run=dry_run,
    )
