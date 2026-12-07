
from collections import Counter

from app.options.features import generate_option_features


def run_feature_audit(eligible_contract_ids):
    feature_counts = Counter()
    missing_counts = Counter()
    quality_counts = Counter()
    contract_row_counts = []
    bad_order_contracts = []

    feature_columns = [
        "ema_9",
        "ema_20",
        "ema_50",
        "rsi_14",
        "macd",
        "macd_signal",
        "atr_14",
        "volatility_20",
        "average_volume_20",
        "relative_volume",
    ]

    for contract_id in eligible_contract_ids:
        rows = generate_option_features(contract_id)

        feature_counts["contracts"] += 1
        feature_counts["rows"] += len(rows)
        contract_row_counts.append(len(rows))

        if any(
            rows[i]["timestamp"] >= rows[i + 1]["timestamp"]
            for i in range(len(rows) - 1)
        ):
            bad_order_contracts.append(contract_id)

        for row in rows:
            for column in feature_columns:
                if row[column] is None:
                    missing_counts[column] += 1

            quality_counts["zero_volume"] += row["is_zero_volume"]
            quality_counts["flat_candles"] += row["is_flat_candle"]
            quality_counts["nonflat_zero_volume"] += (
                row["is_nonflat_zero_volume"]
            )
            quality_counts["unreliable_volume"] += (
                row["volume_quality"] == "unreliable"
            )

    return {
        "feature_counts": dict(feature_counts),
        "missing_counts": dict(missing_counts),
        "quality_counts": dict(quality_counts),
        "minimum_rows": min(contract_row_counts, default=0),
        "maximum_rows": max(contract_row_counts, default=0),
        "bad_order_contracts": bad_order_contracts,
    }
