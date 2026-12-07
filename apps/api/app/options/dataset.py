
import csv
from collections import Counter
from pathlib import Path

from app.models import OptionCandle, OptionContract
from app.options.features import (
    _is_regular_session_candle,
    generate_option_features,
)
from app.options.labels import generate_option_labels
from datetime import timedelta


def _is_nonflat_zero_volume(candle) -> bool:
    return (
        candle.volume == 0
        and not (
            candle.open
            == candle.high
            == candle.low
            == candle.close
        )
    )


def export_option_feature_dataset(
    eligible_contract_ids: list[int],
    output_path: str,
) -> dict:
    """
    Export clean binary option features and labels to CSV.

    Only target_hit and stop_hit rows are exported.
    Rows with non-flat zero-volume entry or outcome candles
    are excluded.

    Processes one contract at a time.
    Raw candles are never modified.
    """
    if not eligible_contract_ids:
        raise ValueError("No eligible contracts supplied")

    contracts = (
        OptionContract.query
        .filter(OptionContract.id.in_(eligible_contract_ids))
        .all()
    )

    contract_map = {
        contract.id: contract
        for contract in contracts
    }

    missing_ids = set(eligible_contract_ids) - set(contract_map)

    if missing_ids:
        raise ValueError(
            f"Option contracts not found: {sorted(missing_ids)}"
        )

    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    metadata_fields = [
        "underlying_symbol",
        "option_symbol",
        "expiry_date",
        "strike_price",
        "option_type",
        "lot_size",
        "tick_size",
    ]

    label_fields = [
        "entry_price",
        "target_price",
        "stop_price",
        "label",
        "label_status",
        "outcome_timestamp",
        "bars_to_outcome",
    ]

    total_rows = 0
    processed_contracts = 0
    excluded_statuses = Counter()
    excluded_bad_entry = 0
    excluded_bad_future = 0
    excluded_bad_entry_and_future = 0

    with output_file.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as csv_file:

        writer = None

        for contract_id in eligible_contract_ids:
            contract = contract_map[contract_id]

            features = generate_option_features(contract_id)
            labels = generate_option_labels(contract_id)

            if not features or not labels:
                continue

            features_by_timestamp = {
                row["timestamp"]: row
                for row in features
            }

            candles = (
                OptionCandle.query
                .filter_by(
                    option_contract_id=contract_id,
                    interval="5m",
                )
                .order_by(OptionCandle.timestamp.asc())
                .all()
            )

            candles = [
                candle for candle in candles
                if _is_regular_session_candle(candle.timestamp)
            ]

            candles_by_timestamp = {
                candle.timestamp: candle
                for candle in candles
            }

            metadata = {
                "underlying_symbol": (
                    contract.underlying_instrument.symbol
                ),
                "option_symbol": contract.symbol,
                "expiry_date": contract.expiry_date.isoformat(),
                "strike_price": str(contract.strike_price),
                "option_type": contract.option_type,
                "lot_size": contract.lot_size,
                "tick_size": str(contract.tick_size),
            }

            for label_row in labels:
                status = label_row["label_status"]

                if status not in ("target_hit", "stop_hit"):
                    excluded_statuses[status] += 1
                    continue

                timestamp = label_row["timestamp"]
                feature = features_by_timestamp.get(timestamp)

                if feature is None:
                    excluded_statuses["missing_feature"] += 1
                    continue

                entry_candle = candles_by_timestamp.get(timestamp)

                if entry_candle is None:
                    excluded_statuses["missing_entry_candle"] += 1
                    continue

                bad_entry = _is_nonflat_zero_volume(entry_candle)

                bars_to_outcome = label_row["bars_to_outcome"]

                if bars_to_outcome is None or bars_to_outcome < 1:
                    excluded_statuses["invalid_bars_to_outcome"] += 1
                    continue

                bad_future = False

                for future_index in range(1, bars_to_outcome + 1):
                    future_timestamp = timestamp + timedelta(minutes=5 * future_index)

                    future_candle = candles_by_timestamp.get(
                        future_timestamp
                    )

                    if (
                        future_candle is None
                        or _is_nonflat_zero_volume(future_candle)
                    ):
                        bad_future = True
                        break

                if bad_entry or bad_future:
                    if bad_entry:
                        excluded_bad_entry += 1

                    if bad_future:
                        excluded_bad_future += 1

                    if bad_entry and bad_future:
                        excluded_bad_entry_and_future += 1

                    continue

                if writer is None:
                    feature_fields = list(features[0].keys())

                    fieldnames = (
                        metadata_fields
                        + feature_fields
                        + label_fields
                    )

                    writer = csv.DictWriter(
                        csv_file,
                        fieldnames=fieldnames,
                    )
                    writer.writeheader()

                label_data = {
                    field: label_row[field]
                    for field in label_fields
                }

                writer.writerow({
                    **metadata,
                    **feature,
                    **label_data,
                })

                total_rows += 1

            processed_contracts += 1

    if writer is None:
        raise ValueError(
            "No clean binary feature rows were generated"
        )

    return {
        "output_path": str(output_file.resolve()),
        "contracts_processed": processed_contracts,
        "total_rows": total_rows,
        "excluded_statuses": dict(excluded_statuses),
        "excluded_bad_entry": excluded_bad_entry,
        "excluded_bad_future": excluded_bad_future,
        "excluded_bad_entry_and_future": (
            excluded_bad_entry_and_future
        ),
    }
