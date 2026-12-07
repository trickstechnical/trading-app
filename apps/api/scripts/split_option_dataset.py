
import csv
from collections import Counter
from datetime import datetime
from pathlib import Path


INPUT_PATH = Path(
    "data/options_clean_binary_expanded_20261207.csv"
)

OUTPUT_DIR = Path("data/ml/expanded_20261207")

TRAIN_RATIO = 0.70
VALIDATION_RATIO = 0.15


def parse_timestamp(value):
    return datetime.fromisoformat(value)


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with INPUT_PATH.open(
        "r",
        newline="",
        encoding="utf-8",
    ) as file:
        reader = csv.DictReader(file)
        fieldnames = reader.fieldnames
        rows = list(reader)

    if not rows:
        raise ValueError("Input dataset is empty")

    session_dates = sorted({
        parse_timestamp(row["timestamp"]).date()
        for row in rows
    })

    if len(session_dates) < 3:
        raise ValueError("Not enough trading sessions")

    train_cut = int(len(session_dates) * TRAIN_RATIO)
    validation_cut = int(
        len(session_dates) * (
            TRAIN_RATIO + VALIDATION_RATIO
        )
    )

    validation_start = session_dates[train_cut]
    test_start = session_dates[validation_cut]

    splits = {
        "train": [],
        "validation": [],
        "test": [],
    }

    purged = Counter()

    for row in rows:
        entry_time = parse_timestamp(row["timestamp"])
        outcome_time = parse_timestamp(row["outcome_timestamp"])

        entry_date = entry_time.date()
        outcome_date = outcome_time.date()

        if entry_date < validation_start:
            if outcome_date >= validation_start:
                purged["train"] += 1
                continue

            splits["train"].append(row)

        elif entry_date < test_start:
            if outcome_date >= test_start:
                purged["validation"] += 1
                continue

            splits["validation"].append(row)

        else:
            splits["test"].append(row)

    for split_name, split_rows in splits.items():
        output_path = OUTPUT_DIR / f"options_{split_name}.csv"

        with output_path.open(
            "w",
            newline="",
            encoding="utf-8",
        ) as file:
            writer = csv.DictWriter(
                file,
                fieldnames=fieldnames,
            )
            writer.writeheader()
            writer.writerows(split_rows)

    print("SESSION-BASED CHRONOLOGICAL SPLIT")
    print("Total rows:", len(rows))
    print("Trading sessions:", len(session_dates))
    print("Train sessions:", train_cut)
    print("Validation sessions:", validation_cut - train_cut)
    print("Test sessions:", len(session_dates) - validation_cut)
    print("Validation starts:", validation_start)
    print("Test starts:", test_start)

    print("\nSPLIT SUMMARY")

    for split_name, split_rows in splits.items():
        labels = Counter(row["label"] for row in split_rows)

        dates = sorted({
            parse_timestamp(row["timestamp"]).date()
            for row in split_rows
        })

        print(f"\n{split_name.upper()}")
        print("Rows:", len(split_rows))
        print("Trading sessions:", len(dates))
        print("Unique contracts:", len({
            row["option_contract_id"]
            for row in split_rows
        }))
        print("Stop labels:", labels["0"])
        print("Target labels:", labels["1"])

        if dates:
            print("First session:", dates[0])
            print("Last session:", dates[-1])

    print("\nPURGED ROWS")
    print("Train:", purged["train"])
    print("Validation:", purged["validation"])

    print("\nOUTPUT FILES")
    for split_name in splits:
        print(OUTPUT_DIR / f"options_{split_name}.csv")


if __name__ == "__main__":
    main()
