
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import Blueprint, jsonify, request
from sqlalchemy import distinct

from app.models import (
    Instrument,
    OptionContract,
    OptionMarketSnapshot,
    OptionsPaperOrder,
    OptionsPaperPosition,
    OptionsPaperTrade,
    PaperAccount,
)
from app.options.signal_generator import generate_option_signal
from app.options.paper_execution import (
    execute_options_paper_buy,
    execute_options_paper_sell,
)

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


DEFAULT_PAPER_ACCOUNT_ID = 1

def serialize_paper_position(position):
    return {
        "id": position.id,
        "account_id": position.account_id,
        "option_contract_id": position.option_contract_id,
        "symbol": position.option_contract.symbol,
        "quantity": position.quantity,
        "average_price": str(position.average_price),
        "total_entry_value": str(position.total_entry_value),
        "entry_charges": str(position.entry_charges),
        "stop_loss": (
            str(position.stop_loss)
            if position.stop_loss is not None
            else None
        ),
        "target_price": (
            str(position.target_price)
            if position.target_price is not None
            else None
        ),
        "updated_at": (
            position.updated_at.isoformat()
            if position.updated_at
            else None
        ),
    }


def serialize_paper_order(order):
    return {
        "id": order.id,
        "account_id": order.account_id,
        "option_contract_id": order.option_contract_id,
        "symbol": order.option_contract.symbol,
        "side": order.side,
        "quantity": order.quantity,
        "price": str(order.price),
        "total_value": str(order.total_value),
        "charges": str(order.charges),
        "status": order.status,
        "order_type": order.order_type,
        "created_at": (
            order.created_at.isoformat()
            if order.created_at
            else None
        ),
    }


def serialize_paper_trade(trade):
    return {
        "id": trade.id,
        "account_id": trade.account_id,
        "option_contract_id": trade.option_contract_id,
        "symbol": trade.option_contract.symbol,
        "order_id": trade.order_id,
        "quantity": trade.quantity,
        "entry_price": str(trade.entry_price),
        "exit_price": str(trade.exit_price),
        "entry_charges": str(trade.entry_charges),
        "exit_charges": str(trade.exit_charges),
        "gross_pnl": str(trade.gross_pnl),
        "net_pnl": str(trade.net_pnl),
        "realized_pnl": str(trade.realized_pnl),
        "exit_reason": trade.exit_reason,
        "created_at": (
            trade.created_at.isoformat()
            if trade.created_at
            else None
        ),
    }


def get_paper_account():
    return PaperAccount.query.filter_by(
        id=DEFAULT_PAPER_ACCOUNT_ID
    ).first()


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


@options_bp.get("/market-snapshot")
def get_option_market_snapshot():
    contract_id_value = request.args.get("option_contract_id")

    if not contract_id_value:
        return jsonify(error="option_contract_id is required"), 400

    try:
        contract_id = int(contract_id_value)

        if contract_id <= 0:
            raise ValueError()

    except (ValueError, TypeError):
        return jsonify(error="option_contract_id must be a positive integer"), 400

    contract = OptionContract.query.get(contract_id)

    if contract is None:
        return jsonify(error="Option contract not found"), 404

    snapshot = (
        OptionMarketSnapshot.query
        .filter_by(option_contract_id=contract.id)
        .order_by(OptionMarketSnapshot.timestamp.desc())
        .first()
    )

    if snapshot is None:
        return jsonify(error="No market snapshot available for this contract"), 404

    return jsonify({
        "option_contract_id": contract.id,
        "symbol": contract.symbol,
        "lot_size": contract.lot_size,
        "tick_size": str(contract.tick_size),
        "timestamp": (
            snapshot.timestamp.isoformat()
            if snapshot.timestamp
            else None
        ),
        "ltp": str(snapshot.ltp) if snapshot.ltp is not None else None,
        "bid_price": (
            str(snapshot.bid_price)
            if snapshot.bid_price is not None
            else None
        ),
        "ask_price": (
            str(snapshot.ask_price)
            if snapshot.ask_price is not None
            else None
        ),
        "bid_size": snapshot.bid_size,
        "ask_size": snapshot.ask_size,
        "volume_traded_today": snapshot.volume_traded_today,
        "open_interest": snapshot.open_interest,
        "implied_volatility": (
            str(snapshot.implied_volatility)
            if snapshot.implied_volatility is not None
            else None
        ),
    }), 200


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


@options_bp.post("/paper/buy")
def options_paper_buy_endpoint():
    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return jsonify(error="A JSON request body is required"), 400

    required_fields = (
        "option_contract_id",
        "lots",
        "price",
        "stop_loss",
        "target_price",
    )

    missing = [
        field for field in required_fields
        if field not in payload
    ]

    if missing:
        return jsonify(
            error="Missing required fields",
            fields=missing,
        ), 400

    try:
        result = execute_options_paper_buy(
            option_contract_id=payload["option_contract_id"],
            lots=payload["lots"],
            price=payload["price"],
            stop_loss=payload["stop_loss"],
            target_price=payload["target_price"],
            account_id=DEFAULT_PAPER_ACCOUNT_ID,
        )

        return jsonify(result), 200

    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@options_bp.post("/paper/sell")
def options_paper_sell_endpoint():
    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return jsonify(error="A JSON request body is required"), 400

    required_fields = (
        "option_contract_id",
        "quantity",
        "price",
    )

    missing = [
        field for field in required_fields
        if field not in payload
    ]

    if missing:
        return jsonify(
            error="Missing required fields",
            fields=missing,
        ), 400

    try:
        result = execute_options_paper_sell(
            option_contract_id=payload["option_contract_id"],
            quantity=payload["quantity"],
            price=payload["price"],
            account_id=DEFAULT_PAPER_ACCOUNT_ID,
            exit_reason=payload.get("exit_reason", "MANUAL"),
        )

        return jsonify(result), 200

    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@options_bp.get("/paper/account")
def get_options_paper_account():
    account = get_paper_account()

    if account is None:
        return jsonify(error="Paper account not found"), 404

    open_positions = (
        OptionsPaperPosition.query
        .filter_by(account_id=account.id)
        .all()
    )

    used_capital = sum(
        (
            Decimal(str(position.total_entry_value))
            + Decimal(str(position.entry_charges))
            for position in open_positions
        ),
        Decimal("0.00"),
    )

    return jsonify({
        "id": account.id,
        "name": account.name,
        "initial_balance": str(account.initial_balance),
        "balance": str(account.balance),
        "used_capital": str(used_capital),
        "created_at": (
            account.created_at.isoformat()
            if account.created_at
            else None
        ),
    })

@options_bp.get("/paper/positions")
def list_options_paper_positions():
    account = get_paper_account()

    if account is None:
        return jsonify(error="Paper account not found"), 404

    positions = (
        OptionsPaperPosition.query
        .filter_by(account_id=account.id)
        .order_by(OptionsPaperPosition.updated_at.desc())
        .all()
    )

    return jsonify({
        "count": len(positions),
        "positions": [
            serialize_paper_position(position)
            for position in positions
        ],
    })


@options_bp.get("/paper/orders")
def list_options_paper_orders():
    account = get_paper_account()

    if account is None:
        return jsonify(error="Paper account not found"), 404

    orders = (
        OptionsPaperOrder.query
        .filter_by(account_id=account.id)
        .order_by(OptionsPaperOrder.created_at.desc())
        .all()
    )

    return jsonify({
        "count": len(orders),
        "orders": [
            serialize_paper_order(order)
            for order in orders
        ],
    })


@options_bp.get("/paper/trades")
def list_options_paper_trades():
    account = get_paper_account()

    if account is None:
        return jsonify(error="Paper account not found"), 404

    trades = (
        OptionsPaperTrade.query
        .filter_by(account_id=account.id)
        .order_by(OptionsPaperTrade.created_at.desc())
        .all()
    )

    total_realized_pnl = sum(
        (
            Decimal(str(trade.realized_pnl))
            for trade in trades
        ),
        Decimal("0.00"),
    )

    return jsonify({
        "count": len(trades),
        "total_realized_pnl": str(total_realized_pnl),
        "trades": [
            serialize_paper_trade(trade)
            for trade in trades
        ],
    })
