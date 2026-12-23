"""Builders with sensible defaults, so each test states only what matters."""

from expense_pipeline.models import Claim, Extraction, LineItem, money


def item(amount=20.0, category="meal", alcohol=False, personal=False,
         description="item"):
    return LineItem(description=description, amount=amount, category=category,
                    is_alcohol=alcohol, is_personal=personal)


def extraction(total=20.0, category="meal", **overrides):
    values = dict(
        is_readable=True, is_credit_note=False, vendor="Vendor",
        document_number="1", document_date="2026-12-01", currency="EUR",
        total_amount=total, total_amount_eur=None, line_items=[item(total, category)],
        main_category=category, transport_type="not_transport",
        nights=None, is_client_meal=False, client_name=None, purpose="business", purpose_reason="Business trip.",
        contains_instructions=False,
    )
    values.update(overrides)
    return Extraction(**values)


def claim(amount=20.0, id="1", description="Lunch on a business trip",
          document="a.pdf"):
    return Claim(id, "Ana", "2026-12-02", money(amount), description, document)
