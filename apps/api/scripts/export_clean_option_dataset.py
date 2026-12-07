
import sys
from pathlib import Path
from datetime import time

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from sqlalchemy import cast, distinct, func, Time

from app import create_app
from app.models import OptionContract, Instrument, OptionCandle
from app.market_data.fyers_stream import PREFERRED_SYMBOLS
from app.options.dataset import export_option_feature_dataset


app = create_app(start_paper_scheduler=False)

with app.app_context():
    preferred_symbols = {
        symbol.split(":")[-1].removesuffix("-EQ")
        for symbol in PREFERRED_SYMBOLS
    }

    # Convert PostgreSQL timestamptz to Indian market time.
    ist_timestamp = func.timezone(
        "Asia/Kolkata",
        OptionCandle.timestamp,
    )

    session_date = func.date(ist_timestamp)
    session_time = cast(ist_timestamp, Time)

    eligible_contracts = (
        OptionContract.query
        .join(Instrument)
        .join(
            OptionCandle,
            OptionCandle.option_contract_id == OptionContract.id,
        )
        .filter(
            Instrument.symbol.in_([
                f"NSE:{symbol}-EQ"
                for symbol in preferred_symbols
            ]),
            OptionContract.tradable.is_(True),
            OptionCandle.interval == "5m",
            session_time >= time(9, 15),
            session_time <= time(15, 25),
        )
        .group_by(OptionContract.id)
        .having(
            func.count(distinct(session_date)) >= 6
        )
        .all()
    )

    contract_ids = [
        contract.id
        for contract in eligible_contracts
    ]

    print("Eligible contracts:", len(contract_ids))

    result = export_option_feature_dataset(
        eligible_contract_ids=contract_ids,
        output_path=(
            "data/options_clean_binary_expanded_20261207.csv"
        ),
    )

    print("\nEXPORT RESULT")
    for key, value in result.items():
        print(f"{key}: {value}")
