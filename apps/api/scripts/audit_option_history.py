import sys
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1])
)

from sqlalchemy import func, distinct

from app import create_app
from app.extensions import db
from app.models import Instrument, OptionContract, OptionCandle
from app.market_data.fyers_stream import PREFERRED_SYMBOLS


app = create_app(start_paper_scheduler=False)

with app.app_context():
    preferred_symbols = {
        symbol.split(":")[-1].removesuffix("-EQ")
        for symbol in PREFERRED_SYMBOLS
    }

    rows = (
        db.session.query(
            Instrument.symbol,
            func.count(OptionCandle.id),
            func.count(distinct(func.date(OptionCandle.timestamp))),
            func.min(OptionCandle.timestamp),
            func.max(OptionCandle.timestamp),
        )
        .join(
            OptionContract,
            OptionContract.underlying_instrument_id == Instrument.id,
        )
        .join(
            OptionCandle,
            OptionCandle.option_contract_id == OptionContract.id,
        )
        .filter(Instrument.symbol.in_([
            f"NSE:{symbol}-EQ"
            for symbol in preferred_symbols
        ]))
        .group_by(Instrument.symbol)
        .order_by(Instrument.symbol)
        .all()
    )

    print("\nOPTION HISTORY BY UNDERLYING\n")

    for symbol, candles, sessions, first, latest in rows:
        print(
            f"{symbol:25} "
            f"Candles: {candles:7} "
            f"Sessions: {sessions:3} "
            f"First: {first} "
            f"Latest: {latest}"
        )

    print("\nTotal underlyings:", len(rows))