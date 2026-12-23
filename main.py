"""Command-line entry point: python main.py"""

import argparse
import logging
import os
import sys
import time
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from expense_pipeline.extraction import GeminiExtractor
from expense_pipeline.pipeline import load_claims, run, write_results


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description="Process employee expense claims.")
    parser.add_argument("--claims", default="claims.csv")
    parser.add_argument("--documents", default="documents")
    parser.add_argument("--policy", default="policy.md")
    parser.add_argument("--output", default="results.csv")
    parser.add_argument("--cache", default=".cache")
    parser.add_argument("--limit", type=int, help="process only the first N claims")
    parser.add_argument("--model", default=os.getenv("GEMINI_MODEL",
                                                     "gemini-flash-lite-latest"))
    parser.add_argument("--rpm", type=int, default=int(os.getenv("GEMINI_RPM", "14")))
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("expense_pipeline").setLevel(logging.INFO)

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        sys.exit("GEMINI_API_KEY is not set. Copy .env.example to .env and add it.")

    started = time.monotonic()
    claims = load_claims(args.claims)[: args.limit]
    extractor = GeminiExtractor(api_key, args.model,
                                Path(args.policy).read_text("utf-8"),
                                args.rpm, args.cache)
    results = run(claims, args.documents, extractor)
    write_results(args.output, results)

    counts = Counter(r.decision.value for r in results)
    print(f"{len(results)} claims in {time.monotonic() - started:.0f} s -> "
          f"{args.output}: " + ", ".join(f"{k} {v}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
