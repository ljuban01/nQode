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
    """
    category = main_category(doc)
    amount = doc.amount_eur

    def result(decision, reasons):
        return Result(claim.id, category,
                      claim.amount_eur if amount is None else amount,
                      decision, " ".join(reasons))

    doubts = _doubts(claim, doc, amount, duplicate_of)
    if doubts:
        return result(Decision.MANUAL_REVIEW, doubts)

    violations = _violations(claim, doc, amount, category)
    if violations:
        return result(Decision.REJECTED, violations)

    if doc.purpose is Purpose.DOUBTFUL and not _is_public_transport(doc, category):
        return result(Decision.MANUAL_REVIEW, [
            f"The stated purpose does not fit the document. {doc.purpose_reason} "
            f"Check the business reason with the employee."])

    if category in PURCHASES and amount > PURCHASE_LIMIT:  # rule 4
        return result(Decision.MANUAL_REVIEW, [
            f"The {category.value} purchase of {amount} EUR is over the "
            f"{PURCHASE_LIMIT} EUR limit. Check that it was needed and approved "
            f"in advance."])

    if category is Category.ACCOMMODATION and not doc.nights:  # rule 3
        return result(Decision.MANUAL_REVIEW, [
            "The number of nights is not stated. Check the length of the stay "
            f"against the limit of {NIGHT_LIMIT} EUR per night."])

    return result(Decision.APPROVED, [_approval(doc, amount, category)])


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


def _doubts(claim, doc, amount, duplicate_of):
    reasons = []
    if not doc.is_readable:
        reasons.append("The document could not be read reliably. Check the "
                       "original for the amount and the items.")
    if duplicate_of:  # rule 9
        reasons.append(f"The same document is also submitted in claim "
                       f"{', '.join(duplicate_of)}. Check which claim is valid so "
                       f"it is paid only once.")
    if doc.is_credit_note or doc.total_amount < 0:  # rule 10
        reasons.append("This is a credit note. Check which original invoice it "
                       "corrects and whether that invoice was already reimbursed.")
    if doc.contains_instructions:
        reasons.append("The document contains text that tries to influence its "
                       "processing. Check that it is authentic.")
    if amount is None:
        reasons.append(f"The total is {money(doc.total_amount)} {doc.currency} and the "
                       f"document gives no EUR amount. Check the converted amount.")
    items_total = sum((money(i.amount) for i in doc.line_items), Decimal())
    if doc.line_items and items_total != money(doc.total_amount):
        reasons.append(f"The line items add up to {items_total}, but the total is "
                       f"{money(doc.total_amount)}. Check the amounts.")
    return reasons


def _violations(claim, doc, amount, category):
    reasons = []
    if claim.amount_eur != amount:  # rule 8
        reasons.append(f"The claim states {claim.amount_eur} EUR, but the document "
                       f"shows {amount} EUR.")
    alcohol = [i.description for i in doc.line_items if i.is_alcohol]
    if alcohol:  # rule 5
        reasons.append(f"Alcohol is not reimbursed: {', '.join(alcohol)}.")

    if _is_public_transport(doc, category):
        return reasons  # rule 2: always approved, so purpose is not checked

    personal = [i.description for i in doc.line_items if i.is_personal]
    if personal:  # rule 6
        reasons.append(f"Personal expenses are not reimbursed: "
                       f"{', '.join(personal)}.")
    elif doc.purpose is Purpose.PERSONAL:
        reasons.append(f"This is a personal expense. {doc.purpose_reason}")
    elif doc.purpose is Purpose.MISSING:  # rules 2 and 7
        reasons.append(f"There is no clear business purpose. {doc.purpose_reason}")

    if category is Category.MEAL:  # rule 1
        if doc.is_client_meal and doc.client_name:
            if amount > CLIENT_MEAL_LIMIT:
                reasons.append(f"The client meal costs {amount} EUR, over the "
                               f"{CLIENT_MEAL_LIMIT} EUR limit.")
        elif amount > MEAL_LIMIT:
            unnamed = (" The higher client limit does not apply because the client "
                       "is not named." if doc.is_client_meal else "")
            reasons.append(f"The meal costs {amount} EUR, over the {MEAL_LIMIT} EUR "
                           f"limit.{unnamed}")
    if category is Category.ACCOMMODATION and doc.nights:  # rule 3
        if _night_price(doc) > NIGHT_LIMIT:
            reasons.append(f"The stay costs {_night_price(doc)} EUR per night, over "
                           f"the {NIGHT_LIMIT} EUR limit.")
    return reasons


def _approval(doc, amount, category):
    if category is Category.MEAL:
        if doc.is_client_meal and doc.client_name:
            return (f"Meal with client {doc.client_name} for {amount} EUR, within the "
                    f"{CLIENT_MEAL_LIMIT} EUR limit.")
        return f"Business meal for {amount} EUR, within the {MEAL_LIMIT} EUR limit."
    if category is Category.TRANSPORT:
        if doc.transport_type is TransportType.PUBLIC:
            return "Public transport is always approved, and the amount matches."
        return f"Business transport, and the amount matches. {doc.purpose_reason}"
    if category is Category.ACCOMMODATION:
        return (f"{doc.nights} night(s) at {_night_price(doc)} EUR per night, "
                f"within the {NIGHT_LIMIT} EUR limit.")
    if category in PURCHASES:
        return (f"Business {category.value} for {amount} EUR, within the "
                f"{PURCHASE_LIMIT} EUR limit. {doc.purpose_reason}")
    return f"Business expense, and the amount matches. {doc.purpose_reason}"
