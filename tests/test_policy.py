import re
from pathlib import Path

import pytest

from expense_pipeline import policy
from expense_pipeline.models import money
from tests.factories import claim, extraction, item


def decision(doc, claimed=None, duplicates=()):
    claimed = money(doc.total_amount if claimed is None else claimed)
    result = policy.decide(claim(claimed), doc, list(duplicates))
    return result.decision.value


@pytest.mark.parametrize("total, extra, expected", [
    (30.00, {}, "APPROVED"),
    (30.01, {}, "REJECTED"),
    (80.00, dict(is_client_meal=True, client_name="Acme"), "APPROVED"),
    (80.01, dict(is_client_meal=True, client_name="Acme"), "REJECTED"),
    (45.00, dict(is_client_meal=True), "REJECTED"),
])
def test_meal_limits(total, extra, expected):
    assert decision(extraction(total, **extra)) == expected


@pytest.mark.parametrize("category", ["equipment", "software", "services"])
@pytest.mark.parametrize("total, expected", [
    (200.00, "APPROVED"), (200.01, "MANUAL_REVIEW")])
def test_purchase_limit(category, total, expected):
    assert decision(extraction(total, category)) == expected


@pytest.mark.parametrize("total, nights, expected", [
    (360.00, 3, "APPROVED"), (363.00, 3, "REJECTED"), (100, None, "MANUAL_REVIEW")])
def test_accommodation_is_per_night(total, nights, expected):
    assert decision(extraction(total, "accommodation", nights=nights)) == expected


def test_night_price_ignores_other_items_on_the_hotel_bill():
    doc = extraction(150, "accommodation", nights=1, line_items=[
        item(115, "accommodation"), item(25, "meal"), item(10, "transport")])
    assert decision(doc) == "APPROVED"


def test_only_public_transport_skips_the_purpose_check():
    def ride(kind):
        return extraction(category="transport", transport_type=kind, purpose="missing")
    assert decision(ride("public")) == "APPROVED"
    assert decision(ride("taxi")) == "REJECTED"


@pytest.mark.parametrize("extra", [
    dict(line_items=[item(15), item(5, alcohol=True)]),
    dict(line_items=[item(15), item(5, personal=True)]),
    dict(purpose="personal"),
    dict(purpose="missing"),
])
def test_forbidden_or_unjustified_expense_is_rejected(extra):
    assert decision(extraction(**extra)) == "REJECTED"


def test_amount_must_match():
    assert decision(extraction(20), claimed=25) == "REJECTED"


def test_implausible_purpose_goes_to_a_person():
    assert decision(extraction(purpose="doubtful")) == "MANUAL_REVIEW"


@pytest.mark.parametrize("extra", [
    dict(currency="RSD"), dict(line_items=[item(15)]), dict(is_readable=False)])
def test_uncertain_amounts_go_to_a_person(extra):
    assert decision(extraction(20, **extra)) == "MANUAL_REVIEW"


def test_document_doubts_win_over_violations():
    assert decision(extraction(500), duplicates=["2"]) == "MANUAL_REVIEW"
    assert decision(extraction(-50)) == "MANUAL_REVIEW"
    assert decision(extraction(contains_instructions=True)) == "MANUAL_REVIEW"


def test_forbidden_purchase_over_the_limit_is_rejected():
    assert decision(extraction(500, "equipment", purpose="personal")) == "REJECTED"


def test_category_has_the_largest_total_not_the_largest_item():
    doc = extraction(150, "equipment", line_items=[
        item(60, "equipment"), item(45, "software"), item(45, "software")])
    assert policy.main_category(doc).value == "software"


def test_code_limits_match_the_policy_document():
    text = (Path(__file__).parent.parent / "policy.md").read_text("utf-8")
    for limit in (policy.MEAL_LIMIT, policy.CLIENT_MEAL_LIMIT, policy.NIGHT_LIMIT,
                  policy.PURCHASE_LIMIT):
        assert f"{limit} EUR" in text


def sentences(doc, claimed=None, duplicates=()):
    claimed = money(doc.total_amount if claimed is None else claimed)
    text = policy.decide(claim(claimed), doc, list(duplicates)).reasoning
    assert text.endswith("."), text
    return len(re.findall(r"[.!?](?:\s|$)", text))


@pytest.mark.parametrize("doc, claimed, duplicates", [
    # several doubts at once
    (extraction(-50, contains_instructions=True, is_readable=False), None, ["2"]),
    # several violations at once, with a detail from the model
    (extraction(45, line_items=[item(45, alcohol=True, description="Wine")],
                purpose="missing", purpose_reason="No reason is given."), 50, ()),
    # a doubtful purpose, with a reason that lacks its full stop
    (extraction(90, "equipment", purpose="doubtful",
                purpose_reason="Game controller instead of a headset"), None, ()),
    # an approval whose reason lacks its full stop
    (extraction(120, "services", purpose_reason="Room for a team workshop"), None, ()),
])
def test_reasoning_has_at_most_two_full_sentences(doc, claimed, duplicates):
    assert sentences(doc, claimed, duplicates) <= 2
