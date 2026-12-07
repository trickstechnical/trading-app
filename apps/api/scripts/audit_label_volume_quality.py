
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from collections import Counter, defaultdict
from datetime import timedelta

from app import create_app, db
from app.models import Instrument, OptionCandle, OptionContract
from app.market_data.fyers_stream import PREFERRED_SYMBOLS
from app.options.labels import generate_option_labels
from app.options.features import _is_regular_session_candle


def is_nonflat_zero_volume(candle):
    return (
        candle.volume == 0
        and not (
            candle.open == candle.high
            == candle.low == candle.close
        )
    )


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

        for contract_id, underlying_symbol in contracts:
            underlying = (
                underlying_symbol.split(":")[-1].removesuffix("-EQ")
            )

            if underlying in preferred_symbols:
                preferred_contracts.append(
                    (contract_id, underlying)
                )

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

        sessions = defaultdict(set)

        for contract_id, timestamp in timestamp_rows:
            if _is_regular_session_candle(timestamp):
                sessions[contract_id].add(timestamp.date())

        eligible_contracts = [
            (contract_id, underlying)
            for contract_id, underlying in preferred_contracts
            if len(sessions[contract_id]) == 6
        ]

        print("Eligible contracts:", len(eligible_contracts))

        totals = Counter()
        by_status = defaultdict(Counter)
        unique_bad_future_candles = set()

        for contract_id, underlying in eligible_contracts:
            candles = (
                OptionCandle.query
                .filter_by(
                    option_contract_id=contract_id,
                    interval="5m",
                )
                .order_by(OptionCandle.timestamp.asc())
                .all()
            )

            candles_by_timestamp = {
                candle.timestamp: candle
                for candle in candles
                if _is_regular_session_candle(candle.timestamp)
            }

            labels = generate_option_labels(contract_id)

            for label in labels:
                timestamp = label["timestamp"]
                status = label["label_status"]

                totals["label_rows"] += 1
                by_status[status]["rows"] += 1

                entry_candle = candles_by_timestamp.get(timestamp)

                bad_entry = (
                    entry_candle is not None
                    and is_nonflat_zero_volume(entry_candle)
                )

                if bad_entry:
                    totals["nonflat_zero_volume_entries"] += 1
                    by_status[status]["bad_entry"] += 1

                if status in ("target_hit", "stop_hit"):
                    future_offsets = range(
                        1,
                        label["bars_to_outcome"] + 1,
                    )
                else:
                    future_offsets = range(1, 4)

                future_candles = [
                    candles_by_timestamp.get(
                        timestamp + timedelta(minutes=5 * offset)
                    )
                    for offset in future_offsets
                ]

                if any(candle is None for candle in future_candles):
                    totals["incomplete_future_windows"] += 1
                    by_status[status]["incomplete_window"] += 1
                    continue

                totals["complete_future_windows"] += 1
                by_status[status]["complete_window"] += 1

                bad_future = [
                    candle
                    for candle in future_candles
                    if is_nonflat_zero_volume(candle)
                ]

                has_bad_future = bool(bad_future)

                if has_bad_future:
                    totals["windows_with_bad_future_candle"] += 1
                    by_status[status]["bad_future_window"] += 1

                    totals["bad_future_candle_exposures"] += len(bad_future)
                    by_status[status]["bad_future_exposures"] += len(bad_future)

                    for candle in bad_future:
                        unique_bad_future_candles.add(
                            (contract_id, candle.timestamp)
                        )

                if status in ("target_hit", "stop_hit"):
                    totals["resolved_rows"] += 1

                    if bad_entry:
                        totals["resolved_bad_entry"] += 1

                    if has_bad_future:
                        totals["resolved_bad_future"] += 1

                    if bad_entry and has_bad_future:
                        totals["resolved_bad_entry_and_future"] += 1

                    if bad_entry or has_bad_future:
                        totals["resolved_affected_rows"] += 1
                        totals[f"affected_{status}"] += 1
                    else:
                        totals["resolved_clean_rows"] += 1
                        totals[f"clean_{status}"] += 1

        print("\nOVERALL")
        for key, value in totals.items():
            print(f"{key}: {value}")

        print(
            "Unique non-flat zero-volume future candles:",
            len(unique_bad_future_candles),
        )

        print("\nBY LABEL STATUS")
        for status, counts in sorted(by_status.items()):
            print(status, dict(counts))

        print("\nRESOLVED LABEL QUALITY SUMMARY")
        resolved = totals["resolved_rows"]
        affected = totals["resolved_affected_rows"]
        clean = totals["resolved_clean_rows"]

        print("\nCLEAN BINARY CLASS DISTRIBUTION")
        print("Clean target labels:", totals["clean_target_hit"])
        print("Clean stop labels:", totals["clean_stop_hit"])
        print("Affected target labels:", totals["affected_target_hit"])
        print("Affected stop labels:", totals["affected_stop_hit"])

        print("Resolved rows:", resolved)
        print("Affected resolved rows:", affected)
        print("Clean resolved rows:", clean)

        if resolved:
            print(
                "Affected percentage: {:.2f}%".format(
                    affected / resolved * 100
                )
            )
            print(
                "Clean percentage: {:.2f}%".format(
                    clean / resolved * 100
                )
            )


if __name__ == "__main__":
    main()
