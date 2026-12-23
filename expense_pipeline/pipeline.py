"""Loads the inputs, runs the stages and writes the results."""

import csv
import hashlib
import logging
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .extraction import ExtractionError
from .models import Category, Claim, Decision, Result, money
from .policy import decide

log = logging.getLogger(__name__)


def load_claims(path) -> list[Claim]:
    with open(path, newline="", encoding="utf-8-sig") as file:
        return [
            Claim(row["id"].strip(), row["employee"].strip(),
                  row["submitted_date"].strip(), money(row["amount_eur"].strip()),
                  row["description"].strip(), row["document"].strip())
            for row in csv.DictReader(file)
        ]


def run(claims, documents_dir, extractor, workers=8) -> list[Result]:
    """Process all claims. One failed document never stops the others."""
    documents_dir = Path(documents_dir)

    def read(claim):
        try:
            # .name keeps a crafted CSV value from leaving the documents folder.
            pdf = (documents_dir / Path(claim.document).name).read_bytes()
            doc = extractor.extract(pdf, claim.description)
        except (OSError, ExtractionError) as error:
            log.error("Claim %s: %s", claim.id, error)
            return None, None, _failure(claim, error)
        except Exception as error:  # an unforeseen SDK error must not stop the run
            log.exception("Claim %s: unexpected error", claim.id)
            return None, None, _failure(claim, error)
        log.info("Claim %s: read %s", claim.id, claim.document)
        return hashlib.sha256(pdf).hexdigest(), doc, None

    # Requests mostly wait for the network, so threads are enough.
    with ThreadPoolExecutor(workers) as pool:
        read_documents = list(pool.map(read, claims))

    duplicates = find_duplicates(
        [(claim.id, digest, doc)
         for claim, (digest, doc, _) in zip(claims, read_documents) if doc])
    return [
        failure or decide(claim, doc, duplicates.get(claim.id, []))
        for claim, (_, doc, failure) in zip(claims, read_documents)
    ]


def find_duplicates(documents) -> dict[str, list[str]]:
    """Map each claim id to the other claims that contain the same document.

    Identical files share a hash. A re-scanned or re-exported copy does not, so
    the invoice identity (number, date, total) is compared as well.
    """
    groups = defaultdict(set)
    for claim_id, digest, doc in documents:
        groups["file", digest].add(claim_id)
        if doc.is_readable and doc.document_date:
            identity = _normalize(doc.document_number) or _normalize(doc.vendor)
            if identity:
                groups[identity, doc.document_date, money(doc.total_amount)].add(
                    claim_id)
    duplicates = defaultdict(set)
    for ids in groups.values():
        for claim_id in ids:
            duplicates[claim_id] |= ids - {claim_id}
    return {claim_id: sorted(others) for claim_id, others in duplicates.items()}


def write_results(path, results):
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["id", "category", "amount_eur", "decision", "reasoning"])
        for r in results:
            writer.writerow([r.id, r.category.value, f"{r.amount_eur:.2f}",
                             r.decision.value, " ".join(r.reasoning.split())])


def _normalize(text):
    return re.sub(r"\W+", "", text or "").casefold()


def _failure(claim, error):
    if isinstance(error, OSError):
        problem = "The document file is missing or cannot be opened"
    elif isinstance(error, ExtractionError):
        problem = f"The document was not processed automatically: {error}"
    else:
        problem = ("The document was not processed automatically because of an "
                   f"unexpected error ({type(error).__name__})")
    return Result(claim.id, Category.OTHER, claim.amount_eur, Decision.MANUAL_REVIEW,
                  f"{problem}. Check the document by hand; the amount shown is the "
                  f"claimed one.")
