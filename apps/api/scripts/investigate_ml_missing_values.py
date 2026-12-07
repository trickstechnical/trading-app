
import csv
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


FILES = [
    "options_train.csv",
    "options_validation.csv",
    "options_test.csv",
]

DATA_DIR = Path("data/ml")

MISSING_FEATURES = [
    "ema_20",
    "ema_50",
    "macd",
    "macd_signal",
    "macd_histogram",
    "volatility_20",
    "average_volume_20",
    "relative_volume",
]


for filename in FILES:
    path = DATA_DIR / filename

    missing_patterns = Counter()
    missing_by_day = defaultdict(Counter)
    examples = []

    with path.open("r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)

        for row in reader:
            missing = tuple(
                column
                for column in MISSING_FEATURES
                if not row[column].strip()
            )

            if not missing:
                continue

            missing_patterns[missing] += 1

            day = datetime.fromisoformat(
                row["timestamp"]
            ).date()

            missing_by_day[str(day)][missing] += 1

            if len(examples) < 10:
                examples.append({
                    "timestamp": row["timestamp"],
                    "option_symbol": row["option_symbol"],
                    "label": row["label"],
                    "missing": missing,
                    "average_volume_20": row["average_volume_20"],
                    "relative_volume": row["relative_volume"],
                })

    print("\n" + "=" * 60)
    print(filename)

    print("\nMISSING VALUE PATTERNS")
    for pattern, count in missing_patterns.most_common(20):
        print(count, pattern)

    print("\nMISSING VALUES BY DAY")
    for day, counts in sorted(missing_by_day.items()):
        print(day, dict(counts))

    print("\nEXAMPLE ROWS")
    for example in examples:
        print(example)
