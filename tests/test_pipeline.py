import csv

from expense_pipeline.extraction import ExtractionError
from expense_pipeline.pipeline import find_duplicates, run, write_results
from tests.factories import claim, extraction


class FakeExtractor:
    def extract(self, pdf, description):
        if pdf == b"bad":
            raise ExtractionError("no valid answer")
        if pdf == b"crash":
            raise ValueError("unexpected response from the SDK")
        return extraction(document_number=pdf.decode())


def test_failures_become_manual_reviews_and_every_claim_has_a_row(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"INV-1")
    (tmp_path / "b.pdf").write_bytes(b"bad")
    (tmp_path / "c.pdf").write_bytes(b"crash")
    claims = [claim(id="1"), claim(id="2", document="b.pdf"),
              claim(id="3", document="missing.pdf"), claim(id="4", document="c.pdf")]
    results = run(claims, tmp_path, FakeExtractor())
    write_results(tmp_path / "out.csv", results)
    rows = list(csv.DictReader(open(tmp_path / "out.csv")))
    assert [(r["id"], r["decision"]) for r in rows] == [
        ("1", "APPROVED"), ("2", "MANUAL_REVIEW"), ("3", "MANUAL_REVIEW"),
        ("4", "MANUAL_REVIEW")]
    assert "ValueError" in rows[3]["reasoning"]
    assert rows[0]["amount_eur"] == "20.00"


def test_duplicates_are_found_by_file_and_by_invoice_identity():
    same = extraction(document_number="INV-7")
    copy = extraction(document_number="inv 7", vendor="Vendor d.o.o.")
    other = extraction(document_number="INV-8")
    found = find_duplicates([
        ("1", "h1", same), ("2", "h2", copy), ("3", "h3", other), ("4", "h3", other)])
    assert found == {"1": ["2"], "2": ["1"], "3": ["4"], "4": ["3"]}
