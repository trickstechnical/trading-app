
import csv
from collections import Counter
from pathlib import Path


DATA_DIR = Path("data/ml")

SPLITS = [
    "options_train.csv",
    "options_validation.csv",
    "options_test.csv",
]

EXCLUDED_COLUMNS = {
    "underlying_symbol",
    "option_symbol",
    "expiry_date",
    "strike_price",
    "option_type",
    "lot_size",
    "tick_size",
    "option_contract_id",
    "timestamp",
    "entry_price",
    "target_price",
    "stop_price",
    "label",
    "label_status",
    "outcome_timestamp",
    "bars_to_outcome",
}


def audit_file(filename):
    path = DATA_DIR / filename

    missing = Counter()
    distinct = {}
    invalid_numeric = Counter()
    total_rows = 0
    feature_columns = None

    with path.open("r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)

        feature_columns = [
            column
            for column in reader.fieldnames
            if column not in EXCLUDED_COLUMNS
        ]

        distinct = {
            column: set()
            for column in feature_columns
        }

        for row in reader:
            total_rows += 1

            for column in feature_columns:
                value = row[column].strip()

                if value == "":
                    missing[column] += 1
                    continue

                distinct[column].add(value)

                if value not in ("True", "False"):
                    try:
                        float(value)
                    except ValueError:
                        invalid_numeric[column] += 1

    print(f"\n{'=' * 60}")
    print(filename)
    print("Rows:", total_rows)
    print("Feature columns:", len(feature_columns))

    print("\nMISSING VALUES")
    for column, count in sorted(missing.items()):
        print(f"{column}: {count}")

    print("\nDISTINCT VALUES")
    for column in feature_columns:
        print(f"{column}: {len(distinct[column])}")

    print("\nNON-NUMERIC VALUES")
    print(dict(invalid_numeric))

    print("\nCONSTANT FEATURES")
    print([
        column
        for column in feature_columns
        if len(distinct[column]) <= 1
    ])

    return total_rows


def main():
    total = 0

    for filename in SPLITS:
        total += audit_file(filename)

    print(f"\nTotal audited rows: {total}")


if __name__ == "__main__":
    main()
