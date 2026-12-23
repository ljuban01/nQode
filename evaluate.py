"""Regression check: compare results.csv with the hand-labelled golden set.

Exits with status 1 on any difference, so it can guard a prompt or model change.
"""

import csv
import sys

FIELDS = ("category", "amount_eur", "decision")


def load(path):
    with open(path, newline="", encoding="utf-8") as file:
        return {row["id"]: row for row in csv.DictReader(file)}


def main():
    results = load(sys.argv[1] if len(sys.argv) > 1 else "results.csv")
    golden = load("tests/golden.csv")
    failed = 0
    for claim_id, expected in golden.items():
        actual = results.get(claim_id, {})
        wrong = [f"{f}: expected {expected[f]}, got {actual.get(f, 'no row')}"
                 for f in FIELDS if actual.get(f) != expected[f]]
        if wrong:
            failed += 1
            print(f"Claim {claim_id}: {'; '.join(wrong)}")
            print(f"  reasoning: {actual.get('reasoning', '')}")
    print(f"{len(golden) - failed}/{len(golden)} claims match the golden set")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
