
import csv
from collections import Counter, defaultdict
from pathlib import Path
from datetime import datetime


CSV_PATH = Path(
    "data/options_clean_binary_expanded_20261207.csv"
)

label_counts = Counter()
status_counts = Counter()
contract_ids = set()
seen_keys = set()
duplicate_rows = 0
missing_values = Counter()
invalid_labels = 0
invalid_label_fields = 0
invalid_prices = 0
invalid_timestamps = 0
chronology = defaultdict(list)
total_rows = 0

required_fields = [
    "option_contract_id",
    "timestamp",
    "atr_14",
    "entry_price",
    "target_price",
    "stop_price",
    "label",
    "label_status",
    "outcome_timestamp",
    "bars_to_outcome",
]

with CSV_PATH.open("r", newline="", encoding="utf-8") as file:
    reader = csv.DictReader(file)

    print("CSV columns:", len(reader.fieldnames))
    print("CSV headers:", reader.fieldnames)

    missing_headers = set(required_fields) - set(reader.fieldnames)

    if missing_headers:
        raise ValueError(
            f"Missing columns: {sorted(missing_headers)}"
        )

    for row in reader:
        total_rows += 1

        contract_id = row["option_contract_id"]
        timestamp = row["timestamp"]
        label = row["label"]

        contract_ids.add(contract_id)
        label_counts[label] += 1
        status_counts[row["label_status"]] += 1

        key = (contract_id, timestamp)

        if key in seen_keys:
            duplicate_rows += 1

        seen_keys.add(key)

        try:
            entry_timestamp = datetime.fromisoformat(timestamp)
            outcome_timestamp = datetime.fromisoformat(
                row["outcome_timestamp"]
            )

            chronology[contract_id].append(entry_timestamp)

            if outcome_timestamp <= entry_timestamp:
                invalid_timestamps += 1

        except (ValueError, TypeError):
            invalid_timestamps += 1

        if label not in ("0", "1"):
            invalid_labels += 1

        for field in required_fields:
            if not row[field]:
                missing_values[field] += 1

        if row["label_status"] not in ("target_hit", "stop_hit"):
            invalid_label_fields += 1

        if row["bars_to_outcome"] not in ("1", "2", "3"):
            invalid_label_fields += 1

        try:
            atr = float(row["atr_14"])
            entry = float(row["entry_price"])
            target = float(row["target_price"])
            stop = float(row["stop_price"])

            if (
                atr <= 0
                or entry <= 0
                or target <= entry
                or stop >= entry
            ):
                invalid_prices += 1

            if label == "1" and (
                abs(target - (entry + 2 * atr)) > 0.0001
                or abs(stop - (entry - atr)) > 0.0001
            ):
                invalid_prices += 1

            if label == "0" and (
                abs(target - (entry + 2 * atr)) > 0.0001
                or abs(stop - (entry - atr)) > 0.0001
            ):
                invalid_prices += 1

        except (ValueError, TypeError):
            invalid_prices += 1


non_chronological_contracts = sum(
    timestamps != sorted(timestamps)
    for timestamps in chronology.values()
)

print("\nDATASET VALIDATION")
print("Total rows:", total_rows)
print("Unique contracts:", len(contract_ids))
print("Unique contract/timestamp pairs:", len(seen_keys))
print("Duplicate rows:", duplicate_rows)
print("Invalid labels:", invalid_labels)
print("Invalid label fields:", invalid_label_fields)
print("Invalid prices:", invalid_prices)
print("Invalid timestamps:", invalid_timestamps)
print("Non-chronological contracts:", non_chronological_contracts)

print("\nLABEL DISTRIBUTION")
print("Stop (0):", label_counts["0"])
print("Target (1):", label_counts["1"])

print("\nLABEL STATUS")
print(dict(status_counts))

print("\nMISSING REQUIRED VALUES")
print(dict(missing_values))

print("\nCONTRACT ROW DISTRIBUTION")

if chronology:
    print(
        "Minimum rows:",
        min(map(len, chronology.values()))
    )
    print(
        "Maximum rows:",
        max(map(len, chronology.values()))
    )

print("\nVALIDATION CHECKS")
print("No duplicates:", duplicate_rows == 0)
print("No invalid labels:", invalid_labels == 0)
print("No invalid label fields:", invalid_label_fields == 0)
print("No invalid prices:", invalid_prices == 0)
print("No invalid timestamps:", invalid_timestamps == 0)
print("Chronological:", non_chronological_contracts == 0)
print("No missing required values:", not missing_values)
