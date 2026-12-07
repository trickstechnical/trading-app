from collections import Counter, defaultdict

from sqlalchemy import func

from app import db
from app.models import Instrument, OptionContract, OptionCandle
from app.market_data.fyers_stream import PREFERRED_SYMBOLS


def run_label_timestamp_audit():
    preferred_symbols = set(PREFERRED_SYMBOLS)

    contract_rows = (
        db.session.query(
            OptionCandle.option_contract_id,
            func.count(OptionCandle.id).label("candle_count"),
        )
        .join(
            OptionContract,
            OptionCandle.option_contract_id == OptionContract.id,
        )
        .join(
            Instrument,
            OptionContract.underlying_instrument_id == Instrument.id,
        )
        .filter(
            Instrument.symbol.in_(preferred_symbols),
            OptionCandle.interval == "5m",
        )
        .group_by(OptionCandle.option_contract_id)
        .all()
    )

    contract_ids = [row.option_contract_id for row in contract_rows]

    timestamps_by_contract = defaultdict(list)

    timestamp_rows = (
        OptionCandle.query
        .filter(
            OptionCandle.option_contract_id.in_(contract_ids),
            OptionCandle.interval == "5m",
        )
        .order_by(
            OptionCandle.option_contract_id,
            OptionCandle.timestamp,
        )
        .with_entities(
            OptionCandle.option_contract_id,
            OptionCandle.timestamp,
        )
        .all()
    )

    for contract_id, timestamp in timestamp_rows:
        timestamps_by_contract[contract_id].append(timestamp)

    gap_counts = Counter()
    session_counts = Counter()
    eligible_contracts = 0
    total_rows = 0

    for contract_id, timestamps in timestamps_by_contract.items():
        sessions = {timestamp.date() for timestamp in timestamps}

        if len(sessions) < 6:
            continue

        eligible_contracts += 1
        total_rows += len(timestamps)
        session_counts[len(sessions)] += 1

        for previous, current in zip(timestamps, timestamps[1:]):
            if previous.date() != current.date():
                continue

            minutes = int(
                (current - previous).total_seconds() / 60
            )
            gap_counts[minutes] += 1

    return {
        "contracts_with_candles": len(contract_ids),
        "eligible_contracts": eligible_contracts,
        "total_rows": total_rows,
        "session_distribution": dict(session_counts),
        "intraday_gap_distribution": dict(sorted(gap_counts.items())),
        "five_minute_gaps": gap_counts[5],
        "gaps_over_fifteen_minutes": sum(
            count
            for minutes, count in gap_counts.items()
            if minutes > 15
        ),
    }