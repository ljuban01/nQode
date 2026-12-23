"""Expense policy as plain, testable code. The rule numbers refer to policy.md."""

from collections import defaultdict
from decimal import Decimal

from .models import (
    Category, Claim, Decision, Extraction, Purpose, Result, TransportType, money)

MEAL_LIMIT = Decimal("30")
CLIENT_MEAL_LIMIT = Decimal("80")
NIGHT_LIMIT = Decimal("120")
PURCHASE_LIMIT = Decimal("200")
PURCHASES = {Category.EQUIPMENT, Category.SOFTWARE, Category.SERVICES}


def decide(claim: Claim, doc: Extraction, duplicate_of: list[str]) -> Result:
    """Apply the policy to one document.

    Order matters. Doubts about the document itself come first, because no other
    rule can be trusted until a person resolves them. Clear violations come next,
    so a forbidden purchase over 200 EUR is rejected, not sent to review.

    Every explanation has at most two sentences: what was found, and one
    sentence of detail or of what to check.
    """
    category = main_category(doc)
    amount = doc.amount_eur

    def result(decision, reasoning):
        return Result(claim.id, category,
                      claim.amount_eur if amount is None else amount,
                      decision, reasoning)

    doubts = _doubts(doc, amount, duplicate_of)
    if doubts:
        problems, checks = zip(*doubts)
        return result(Decision.MANUAL_REVIEW,
                      _explain(problems, "check " + "; ".join(checks)))

    violations, detail = _violations(claim, doc, amount, category)
    if violations:
        return result(Decision.REJECTED, _explain(violations, detail))

    if doc.purpose is Purpose.DOUBTFUL and not _is_public_transport(doc, category):
        return result(Decision.MANUAL_REVIEW, _explain(
            [doc.purpose_reason or "the stated purpose does not fit the document"],
            "check the business reason with the employee, since the stated purpose "
            "does not fit the document"))

    if category in PURCHASES and amount > PURCHASE_LIMIT:  # rule 4
        return result(Decision.MANUAL_REVIEW, _explain(
            [f"the {category.value} purchase of {amount} EUR is over the "
             f"{PURCHASE_LIMIT} EUR limit"],
            "check that it was needed and approved in advance"))

    if category is Category.ACCOMMODATION and not doc.nights:  # rule 3
        return result(Decision.MANUAL_REVIEW, _explain(
            ["the number of nights is not stated"],
            f"check the length of the stay against the limit of {NIGHT_LIMIT} EUR "
            f"per night"))

    return result(Decision.APPROVED, _approval(doc, amount, category))


def main_category(doc: Extraction) -> Category:
    """The category with the largest total, computed here, not by the model."""
    totals = _category_totals(doc)
    if not totals:
        return doc.main_category
    largest = max(totals.values(), key=abs)
    leaders = [c for c, total in totals.items() if abs(total) == abs(largest)]
    return doc.main_category if doc.main_category in leaders else leaders[0]


def _category_totals(doc):
    totals = defaultdict(Decimal)
    for item in doc.line_items:
        totals[item.category] += money(item.amount)
    return totals


def _night_price(doc):
    """Only the lodging itself counts, not dinner or parking on the same bill."""
    lodging = _category_totals(doc)[Category.ACCOMMODATION] or money(doc.total_amount)
    return money(lodging / doc.nights)


def _is_public_transport(doc, category):
    return (category is Category.TRANSPORT
            and doc.transport_type is TransportType.PUBLIC)


def _sentence(text):
    """Text as one sentence: capitalised, single-spaced, ending in a full stop."""
    text = " ".join(str(text or "").split())
    if not text:
        return ""
    text = text[0].upper() + text[1:]
    return text if text.rstrip("\"')")[-1:] in (".", "!", "?") else text + "."


def _explain(problems, follow_up=""):
    """All problems in one sentence, then at most one sentence of follow-up.

    Each problem comes from code or the model as a clause or a sentence; its own
    full stop is dropped so that several problems join into one sentence.
    """
    clauses = [" ".join(str(p).split()).rstrip(". ") for p in problems]
    first = _sentence("; ".join(c for c in clauses if c))
    return " ".join(s for s in (first, _sentence(follow_up)) if s)


def _doubts(doc, amount, duplicate_of):
    """Pairs of (problem, what a person should check)."""
    doubts = []
    if not doc.is_readable:
        doubts.append(("the document could not be read reliably",
                       "the original for the amount and the items"))
    if duplicate_of:  # rule 9
        doubts.append((f"the same document is also submitted in claim "
                       f"{', '.join(duplicate_of)}",
                       "which claim is valid so it is paid only once"))
    if doc.is_credit_note or doc.total_amount < 0:  # rule 10
        doubts.append(("this is a credit note",
                       "which original invoice it corrects and whether that "
                       "invoice was already reimbursed"))
    if doc.contains_instructions:
        doubts.append(("the document contains text that tries to influence its "
                       "processing", "that the document is authentic"))
    if amount is None:
        doubts.append((f"the total is {money(doc.total_amount)} {doc.currency} and "
                       f"the document gives no EUR amount", "the converted amount"))
    items_total = sum((money(i.amount) for i in doc.line_items), Decimal())
    if doc.line_items and items_total != money(doc.total_amount):
        doubts.append((f"the line items add up to {items_total}, but the total is "
                       f"{money(doc.total_amount)}", "the amounts"))
    return doubts


def _violations(claim, doc, amount, category):
    """The broken rules, and one sentence of detail from the model, if any."""
    problems, detail = [], ""
    if claim.amount_eur != amount:  # rule 8
        problems.append(f"the claim states {claim.amount_eur} EUR, but the document "
                        f"shows {amount} EUR")
    alcohol = [i.description for i in doc.line_items if i.is_alcohol]
    if alcohol:  # rule 5
        problems.append(f"alcohol is not reimbursed ({', '.join(alcohol)})")

    if _is_public_transport(doc, category):
        return problems, detail  # rule 2: always approved, so purpose is not checked

    personal = [i.description for i in doc.line_items if i.is_personal]
    if personal:  # rule 6
        problems.append(f"personal expenses are not reimbursed "
                        f"({', '.join(personal)})")
    elif doc.purpose is Purpose.PERSONAL:
        problems.append("this is a personal expense")
        detail = doc.purpose_reason
    elif doc.purpose is Purpose.MISSING:  # rules 2 and 7
        problems.append("there is no clear business purpose")
        detail = doc.purpose_reason

    if category is Category.MEAL:  # rule 1
        if doc.is_client_meal and doc.client_name:
            if amount > CLIENT_MEAL_LIMIT:
                problems.append(f"the client meal costs {amount} EUR, over the "
                                f"{CLIENT_MEAL_LIMIT} EUR limit")
        elif amount > MEAL_LIMIT:
            unnamed = (", and the higher client limit does not apply because the "
                       "client is not named" if doc.is_client_meal else "")
            problems.append(f"the meal costs {amount} EUR, over the {MEAL_LIMIT} EUR "
                            f"limit{unnamed}")
    if category is Category.ACCOMMODATION and doc.nights:  # rule 3
        if _night_price(doc) > NIGHT_LIMIT:
            problems.append(f"the stay costs {_night_price(doc)} EUR per night, over "
                            f"the {NIGHT_LIMIT} EUR limit")
    return problems, detail


def _approval(doc, amount, category):
    if category is Category.MEAL:
        if doc.is_client_meal and doc.client_name:
            return (f"Meal with client {doc.client_name} for {amount} EUR, within the "
                    f"{CLIENT_MEAL_LIMIT} EUR limit.")
        return f"Business meal for {amount} EUR, within the {MEAL_LIMIT} EUR limit."
    if category is Category.TRANSPORT:
        if doc.transport_type is TransportType.PUBLIC:
            return "Public transport is always approved, and the amount matches."
        return _explain(["business transport, and the amount matches"],
                        doc.purpose_reason)
    if category is Category.ACCOMMODATION:
        return (f"{doc.nights} night(s) at {_night_price(doc)} EUR per night, "
                f"within the {NIGHT_LIMIT} EUR limit.")
    if category in PURCHASES:
        return _explain([f"business {category.value} for {amount} EUR, within the "
                         f"{PURCHASE_LIMIT} EUR limit"], doc.purpose_reason)
    return _explain(["business expense, and the amount matches"], doc.purpose_reason)
