import json

from flask import Blueprint, jsonify, request

from app.models import Instrument, Signal

signals_bp = Blueprint("signals", __name__, url_prefix="/api/signals")

ALLOWED_SYMBOLS = {
    "NSE:SBIN-EQ",
    "NSE:NIFTY50-INDEX",
}


@signals_bp.get("/latest")
def get_latest_signal():
    symbol = request.args.get("symbol", "NSE:SBIN-EQ").strip()

    if symbol not in ALLOWED_SYMBOLS:
        return jsonify(
            {
                "error": "Unsupported symbol",
                "allowed_symbols": sorted(ALLOWED_SYMBOLS),
            }
        ), 400

    instrument = Instrument.query.filter_by(symbol=symbol).first()

    if instrument is None:
        return jsonify(
            {
                "error": "Instrument not found",
                "symbol": symbol,
            }
        ), 404

    latest_signal = (
        Signal.query.filter_by(instrument_id=instrument.id)
        .order_by(
            Signal.candle_timestamp.desc(),
            Signal.created_at.desc(),
        )
        .first()
    )

    if latest_signal is None:
        return jsonify(
            {
                "error": "No signals found for this symbol",
                "symbol": symbol,
            }
        ), 404

    try:
        details = json.loads(latest_signal.reason)

        if not isinstance(details, dict):
            details = {"reason": latest_signal.reason}

    except (TypeError, json.JSONDecodeError):
        details = {"reason": latest_signal.reason}

    return jsonify(
        {
            "symbol": symbol,
            "interval": "5m",
            **details,
            "signal": latest_signal.action,
            "timestamp": latest_signal.candle_timestamp.isoformat(),
            "created_at": (
                latest_signal.created_at.isoformat() if latest_signal.created_at else None
            ),
        }
    ), 200
