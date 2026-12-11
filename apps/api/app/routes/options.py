from datetime import date
from decimal import Decimal, InvalidOperation

from flask import Blueprint, jsonify, request
from sqlalchemy import distinct

from app.models import Instrument, OptionContract
from app.options.signal_generator import generate_option_signal

options_bp = Blueprint("options", __name__)


def get_active_contracts_query():
    return OptionContract.query.filter(
        OptionContract.tradable.is_(True),
        OptionContract.expiry_date >= date.today(),
    )


def serialize_contract(contract):
    return {
        "id": contract.id,
        "symbol": contract.symbol,
        "underlying_instrument_id": contract.underlying_instrument_id,
        "exchange": contract.exchange,
        "expiry_date": contract.expiry_date.isoformat(),
        "strike_price": str(contract.strike_price),
        "option_type": contract.option_type,
        "lot_size": contract.lot_size,
        "tick_size": str(contract.tick_size),
        "tradable": contract.tradable,
    }


@options_bp.get("/underlyings")
def list_option_underlyings():
    rows = (
        Instrument.query.join(
            OptionContract,
            OptionContract.underlying_instrument_id == Instrument.id,
        )
        .filter(
            OptionContract.tradable.is_(True),
            OptionContract.expiry_date >= date.today(),
        )
        .distinct()
        .order_by(Instrument.symbol)
        .all()
    )

    return jsonify(
        {
            "count": len(rows),
            "underlyings": [
                {
                    "id": instrument.id,
                    "symbol": instrument.symbol,
                    "name": instrument.name,
                    "exchange": instrument.exchange,
                }
                for instrument in rows
            ],
        }
    )


@options_bp.get("/contracts/expiries")
def list_option_expiries():
    underlying_symbol = request.args.get("underlying_symbol")

    if not underlying_symbol:
        return jsonify(error="underlying_symbol is required"), 400

    instrument = Instrument.query.filter_by(symbol=underlying_symbol).first()

    if instrument is None:
        return jsonify(error="Underlying instrument not found"), 404

    expiries = (
        get_active_contracts_query()
        .with_entities(distinct(OptionContract.expiry_date))
        .filter(OptionContract.underlying_instrument_id == instrument.id)
        .order_by(OptionContract.expiry_date.asc())
        .all()
    )

    expiry_dates = [row[0].isoformat() for row in expiries]

    return jsonify(
        {
            "underlying_symbol": instrument.symbol,
            "count": len(expiry_dates),
            "expiries": expiry_dates,
        }
    )


@options_bp.get("/contracts")
def list_option_contracts():
    underlying_symbol = request.args.get("underlying_symbol")
    expiry_value = request.args.get("expiry")
    option_type = request.args.get("option_type")

    if not underlying_symbol or not expiry_value:
        return jsonify(error="underlying_symbol and expiry are required"), 400

    try:
        expiry = date.fromisoformat(expiry_value)
    except ValueError:
        return jsonify(error="expiry must be YYYY-MM-DD"), 400

    if option_type:
        option_type = option_type.upper()

        if option_type not in ("CE", "PE"):
            return jsonify(error="option_type must be CE or PE"), 400

    instrument = Instrument.query.filter_by(symbol=underlying_symbol).first()

    if instrument is None:
        return jsonify(error="Underlying instrument not found"), 404

    query = get_active_contracts_query().filter(
        OptionContract.underlying_instrument_id == instrument.id,
        OptionContract.expiry_date == expiry,
    )

    if option_type:
        query = query.filter(OptionContract.option_type == option_type)

    contracts = query.order_by(
        OptionContract.strike_price.asc(),
        OptionContract.option_type.asc(),
    ).all()

    return jsonify(
        {
            "underlying_symbol": instrument.symbol,
            "expiry": expiry.isoformat(),
            "option_type": option_type,
            "count": len(contracts),
            "contracts": [serialize_contract(contract) for contract in contracts],
        }
    )


@options_bp.get("/contracts/atm")
def get_atm_contracts():
    underlying_symbol = request.args.get("underlying_symbol")
    expiry_value = request.args.get("expiry")
    underlying_price_value = request.args.get("underlying_price")

    if not all(
        (
            underlying_symbol,
            expiry_value,
            underlying_price_value,
        )
    ):
        return jsonify(error=("underlying_symbol, expiry, and underlying_price are required")), 400

    try:
        expiry = date.fromisoformat(expiry_value)
        underlying_price = Decimal(underlying_price_value)

        if not underlying_price.is_finite() or underlying_price <= 0:
            raise ValueError()

    except (ValueError, InvalidOperation):
        return jsonify(error="Invalid expiry or underlying_price"), 400

    instrument = Instrument.query.filter_by(symbol=underlying_symbol).first()

    if instrument is None:
        return jsonify(error="Underlying instrument not found"), 404

    query = get_active_contracts_query().filter(
        OptionContract.underlying_instrument_id == instrument.id,
        OptionContract.expiry_date == expiry,
    )

    strikes = [row[0] for row in query.with_entities(distinct(OptionContract.strike_price)).all()]

    if not strikes:
        return jsonify(error="No active option contracts found for this expiry"), 404

    atm_strike = min(
        strikes,
        key=lambda strike: abs(strike - underlying_price),
    )

    contracts = (
        query.filter(OptionContract.strike_price == atm_strike)
        .order_by(OptionContract.option_type.asc())
        .all()
    )

    return jsonify(
        {
            "underlying_symbol": instrument.symbol,
            "expiry": expiry.isoformat(),
            "underlying_price": str(underlying_price),
            "atm_strike": str(atm_strike),
            "contracts": [serialize_contract(contract) for contract in contracts],
        }
    )


@options_bp.post("/signals/generate")
def generate_option_signal_endpoint():
    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return jsonify(error="A JSON request body is required"), 400

    if "underlying_instrument_id" not in payload:
        return jsonify(error="underlying_instrument_id is required"), 400

    underlying_id_value = payload["underlying_instrument_id"]

    if underlying_id_value is None or isinstance(underlying_id_value, bool):
        return jsonify(
            error="underlying_instrument_id must be a positive integer"
        ), 400

    try:
        underlying_instrument_id = int(str(underlying_id_value).strip())

        if underlying_instrument_id <= 0:
            raise ValueError()

    except (ValueError, TypeError):
        return jsonify(error="underlying_instrument_id must be a positive integer"), 400

    instrument = Instrument.query.get(underlying_instrument_id)

    if instrument is None:
        return jsonify(error="Underlying instrument not found"), 404

    threshold_value = payload.get("ml_threshold", 0.55)

    try:
        threshold = Decimal(str(threshold_value))

        if (
            isinstance(threshold_value, bool)
            or not threshold.is_finite()
            or threshold < 0
            or threshold > 1
        ):
            raise ValueError()

    except (ValueError, TypeError, InvalidOperation):
        return jsonify(error="ml_threshold must be between 0 and 1"), 400

    result = generate_option_signal(
        underlying_instrument_id=underlying_instrument_id,
        ml_threshold=float(threshold),
    )

    return jsonify(result), 200