import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from collections import Counter, defaultdict

from app import create_app, db
from app.models import Instrument, OptionCandle, OptionContract
from app.market_data.fyers_stream import PREFERRED_SYMBOLS
from app.options.features import _is_regular_session_candle
from app.options.labels import generate_option_labels


def main():
    app = create_app(start_paper_scheduler=False)

    with app.app_context():
        preferred_symbols = {
            symbol.split(":")[-1].removesuffix("-EQ")
            for symbol in PREFERRED_SYMBOLS
        }

        contracts = (
            db.session.query(
                OptionContract.id,
                OptionContract.option_type,
                Instrument.symbol,
            )
            .join(
                Instrument,
                OptionContract.underlying_instrument_id == Instrument.id,
            )
            .join(
                OptionCandle,
                OptionCandle.option_contract_id == OptionContract.id,
            )
            .filter(OptionCandle.interval == "5m")
            .distinct()
            .all()
        )

        preferred_contracts = []

        for contract_id, option_type, underlying_symbol in contracts:
            underlying_code = (
                underlying_symbol.split(":")[-1].removesuffix("-EQ")
            )

            if underlying_code in preferred_symbols:
                preferred_contracts.append(
                    (contract_id, option_type, underlying_code)
                )

        print("Preferred contracts with candles:", len(preferred_contracts))

        contract_ids = [row[0] for row in preferred_contracts]

        timestamp_rows = (
            db.session.query(
                OptionCandle.option_contract_id,
                OptionCandle.timestamp,
            )
            .filter(
                OptionCandle.option_contract_id.in_(contract_ids),
                OptionCandle.interval == "5m",
            )
            .all()
        )

        sessions_by_contract = defaultdict(set)

        for contract_id, timestamp in timestamp_rows:
            if _is_regular_session_candle(timestamp):
                sessions_by_contract[contract_id].add(timestamp.date())

        eligible_contracts = [
            row
            for row in preferred_contracts
            if len(sessions_by_contract[row[0]]) == 6
        ]

        print("Contracts with exactly 6 sessions:", len(eligible_contracts))

        all_labels = []
        status_by_type = defaultdict(Counter)
        labels_by_underlying = defaultdict(Counter)

        for contract_id, option_type, underlying in eligible_contracts:
            labels = generate_option_labels(contract_id)

            all_labels.extend(labels)

            for label in labels:
                status = label["label_status"]

                status_by_type[option_type][status] += 1
                labels_by_underlying[underlying][status] += 1

        label_counts = Counter(row["label"] for row in all_labels)
        status_counts = Counter(row["label_status"] for row in all_labels)

        resolved = label_counts[0] + label_counts[1]

        print("\nTOTALS")
        print("Total label rows:", len(all_labels))
        print("Label distribution:", label_counts)
        print("Status distribution:", status_counts)
        print("Resolved outcomes:", resolved)

        if resolved:
            print("Target rate among resolved: {:.2f}%".format(
                label_counts[1] / resolved * 100
            ))
            print("Stop rate among resolved: {:.2f}%".format(
                label_counts[0] / resolved * 100
            ))

        print("\nBY OPTION TYPE")
        for option_type, counts in sorted(status_by_type.items()):
            print(option_type, dict(counts))

        print("\nBY UNDERLYING")
        for underlying, counts in sorted(labels_by_underlying.items()):
            target = counts["target_hit"]
            stop = counts["stop_hit"]
            resolved_count = target + stop

            target_rate = (
                target / resolved_count * 100
                if resolved_count
                else 0
            )

            print(
                underlying,
                "target:", target,
                "stop:", stop,
                "no-hit:", counts["no_hit_within_horizon"],
                "resolved target rate: {:.2f}%".format(target_rate),
            )


if __name__ == "__main__":
    main()