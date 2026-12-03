"""Classification rules, including the cases the samples do not cover."""

from __future__ import annotations

from decimal import Decimal

import pytest

from era_explainer.catalog import load_all_samples
from era_explainer.classify import (
    APPEAL,
    BILL,
    CONTRACTUAL,
    DENIAL,
    PATIENT,
    REBILL,
    REVIEW,
    UNCLASSIFIED,
    UNDERPAYMENT,
    WRITE_OFF,
    classify_adjustment,
    classify_remittance,
)
from era_explainer.codes import CARC_CODES, CODE_LIST_RETRIEVED, RARC_CODES
from era_explainer.parse_remit import parse_text
from era_explainer.summarize import summarize
from tests.edi_factory import remittance


RULES = [
    ("CO", "45", CONTRACTUAL, WRITE_OFF, False, False),
    ("PR", "45", PATIENT, BILL, False, True),
    ("PR", "1", PATIENT, BILL, False, True),
    ("PR", "2", PATIENT, BILL, False, True),
    ("PR", "3", PATIENT, BILL, False, True),
    ("CO", "1", UNCLASSIFIED, REVIEW, False, False),
    ("CO", "59", CONTRACTUAL, WRITE_OFF, False, False),
    ("CO", "253", CONTRACTUAL, WRITE_OFF, False, False),
    ("PI", "45", UNCLASSIFIED, REVIEW, False, False),
    ("OA", "45", UNCLASSIFIED, REVIEW, False, False),
    ("CO", "16", DENIAL, REBILL, True, False),
    ("CO", "4", DENIAL, REBILL, True, False),
    ("CO", "252", DENIAL, REBILL, True, False),
    ("CO", "109", DENIAL, REBILL, True, False),
    ("CO", "50", DENIAL, APPEAL, True, False),
    ("CO", "29", DENIAL, REVIEW, True, False),
    ("CO", "197", DENIAL, REVIEW, True, False),
    ("OA", "18", DENIAL, REVIEW, True, False),
    ("CO", "97", DENIAL, REVIEW, True, False),
    ("CO", "234", DENIAL, REVIEW, True, False),
    ("PR", "96", DENIAL, BILL, False, True),
    ("CO", "96", DENIAL, REVIEW, True, False),
    ("PR", "204", DENIAL, BILL, False, True),
    ("CO", "204", DENIAL, REVIEW, True, False),
    ("OA", "96", DENIAL, REVIEW, True, False),
    ("PI", "197", DENIAL, REVIEW, True, False),
    ("CO", "999", UNCLASSIFIED, REVIEW, False, False),
]


@pytest.mark.parametrize("group,carc,classification,action,payer_risk,patient_balance", RULES)
def test_adjustment_rules(group, carc, classification, action, payer_risk, patient_balance):
    decision = classify_adjustment(group, carc, Decimal("10.00"))
    assert decision.classification == classification
    assert decision.action == action
    assert decision.payer_risk is payer_risk
    assert decision.patient_balance is patient_balance
    flags = [decision.contractual, decision.patient_balance, decision.payer_risk]
    assert sum(flags) <= 1
    if classification == CONTRACTUAL:
        assert decision.contractual is True
    else:
        assert decision.contractual is False


def test_negative_amount_is_called_a_reversal():
    decision = classify_adjustment("CO", "45", Decimal("-5.00"))
    assert decision.classification == CONTRACTUAL
    assert "negative" in decision.explanation


def test_unknown_code_does_not_invent_a_denial():
    decision = classify_adjustment("CO", "999", Decimal("80.00"))
    assert decision.classification == UNCLASSIFIED
    assert "x12.org" in decision.explanation
    assert CODE_LIST_RETRIEVED in decision.explanation


def test_stored_descriptions_are_the_x12_sentence_not_the_metadata():
    for entry in list(CARC_CODES.values()) + list(RARC_CODES.values()):
        assert "Start:" not in entry.official
        assert "Last Modified" not in entry.official
        assert entry.plain
        assert entry.plain != entry.official


def test_sample_outcomes():
    by_name = {remit.source_name: remit for remit in load_all_samples()}

    clean = by_name["01_clean_payment.835"].claims[0].service_lines[0]
    assert clean.adjustments == []
    assert clean.underpayment is None
    assert clean.allowed == Decimal("95.00")

    contractual = by_name["02_contractual_adjustment.835"].claims[0].service_lines[0]
    assert contractual.adjustments[0].classification == CONTRACTUAL
    assert contractual.adjustments[0].action == WRITE_OFF
    assert contractual.underpayment is None
    assert contractual.remarks[0].code == "N381"
    assert contractual.remarks[0].is_alert is True

    deductible = by_name["03_deductible_coinsurance.835"].claims[0].service_lines[0]
    assert [item.classification for item in deductible.adjustments] == [
        CONTRACTUAL,
        PATIENT,
        PATIENT,
    ]
    assert deductible.patient_responsibility == Decimal("59.00")
    assert deductible.underpayment is None

    timely = by_name["04_timely_filing.835"].claims[0].service_lines[0]
    assert timely.adjustments[0].classification == DENIAL
    assert timely.adjustments[0].action == REVIEW
    assert timely.adjustments[0].payer_risk is True
    assert timely.underpayment is None
    assert timely.remarks[0].code == "N211"

    missing = by_name["05_missing_information.835"].claims[0].service_lines[0]
    assert missing.adjustments[0].action == REBILL
    assert [remark.code for remark in missing.remarks] == ["M76", "MA130"]
    assert "unprocessable" in missing.remarks[1].official

    auth = by_name["06_authorization_denial.835"].claims[0].service_lines[0]
    assert auth.adjustments[0].carc == "197"
    assert auth.adjustments[0].action == REVIEW
    assert auth.underpayment is None
    assert auth.remarks[0].code == "M62"

    duplicate = by_name["07_duplicate.835"].claims[0].service_lines[0]
    assert duplicate.adjustments[0].group == "OA"
    assert duplicate.adjustments[0].classification == DENIAL
    assert "not new money" in duplicate.adjustments[0].explanation

    noncovered = by_name["08_noncovered_service.835"].claims[0].service_lines[0]
    assert noncovered.adjustments[0].classification == DENIAL
    assert noncovered.adjustments[0].action == BILL
    assert noncovered.adjustments[0].patient_balance is True
    assert noncovered.adjustments[0].payer_risk is False
    assert noncovered.underpayment is None

    underpaid = by_name["09_underpayment.835"].claims[0].service_lines[0]
    assert underpaid.adjustments[0].classification == CONTRACTUAL
    assert underpaid.adjustments[0].action == WRITE_OFF
    assert underpaid.allowed == Decimal("100.00")
    assert underpaid.underpayment is not None
    assert underpaid.underpayment.classification == UNDERPAYMENT
    assert underpaid.underpayment.shortfall == Decimal("40.00")
    assert underpaid.underpayment.action == REVIEW
    assert "fake" in underpaid.underpayment.explanation

    bundling = by_name["10_partial_bundling.835"].claims[0]
    visit, injection = bundling.service_lines
    assert visit.paid == Decimal("95.00")
    assert visit.underpayment is None
    assert injection.adjustments[0].carc == "97"
    assert injection.adjustments[0].classification == DENIAL
    assert injection.adjustments[0].payer_risk is True
    assert injection.underpayment is None
    assert injection.remarks[0].code == "M14"
    assert injection.remarks[0].official.startswith("No separate payment")


def test_claim_level_denial_is_not_also_an_underpayment():
    text = remittance(
        [
            "CLP*FAKE-CLM-2001*4*210.00*0.00*0.00*CI*FAKEICN2001",
            "CAS*CO*29*210.00",
            "NM1*QC*1*SAMPLE*TAYLOR****MI*FAKE2001",
            "SVC*HC:99203*210.00*0.00**1",
            "DTM*472*20240601",
        ]
    )
    remit = classify_remittance(parse_text(text))
    line = remit.claims[0].service_lines[0]
    assert line.underpayment is None
    assert remit.claims[0].adjustments[0].payer_risk is True


def _reversal_text(status: str = "22") -> str:
    return remittance(
        [
            f"CLP*FAKE-CLM-2005*{status}*-150.00*-95.00*0.00*CI*FAKEICN2005",
            "NM1*QC*1*SAMPLE*TAYLOR****MI*FAKE2005",
            "SVC*HC:99214*-150.00*-95.00**1",
            "CAS*CO*45*-55.00",
            "AMT*B6*-95.00",
        ],
        payment="-95.00",
    )


@pytest.mark.parametrize("status", ["22", "1"])
def test_reversal_is_not_an_underpayment(status):
    """A takeback has negative paid and allowed. It is not a $190 shortfall.

    Status 22 is the reversal code. Status 1 with negative amounts covers a
    payer that reverses without using 22.
    """
    remit = classify_remittance(parse_text(_reversal_text(status)))
    claim = remit.claims[0]
    line = claim.service_lines[0]
    assert claim.status_code == status
    assert line.allowed == Decimal("-95.00")
    assert line.underpayment is None
    summary = summarize([remit])
    assert summary.underpayment_at_risk == Decimal("0.00")
    assert summary.money_at_risk == Decimal("0.00")


def test_reversal_does_not_change_the_sample_totals():
    reversal = classify_remittance(parse_text(_reversal_text()))
    samples = summarize(load_all_samples())
    combined = summarize(load_all_samples() + [reversal])
    assert samples.billed == Decimal("1650.00")
    assert samples.paid == Decimal("466.00")
    assert samples.money_at_risk == Decimal("755.00")
    assert samples.patient_balance == Decimal("99.00")
    assert combined.underpayment_at_risk == samples.underpayment_at_risk == Decimal("40.00")
    assert combined.money_at_risk == samples.money_at_risk


def test_low_allowed_with_only_deductible_is_an_underpayment():
    """Patient cost-share does not hide a short allowed amount."""
    text = remittance(
        [
            "CLP*FAKE-CLM-2004*1*180.00*0.00*80.00*CI*FAKEICN2004",
            "NM1*QC*1*SAMPLE*TAYLOR****MI*FAKE2004",
            "SVC*HC:99213*180.00*0.00**1",
            "CAS*CO*45*100.00",
            "CAS*PR*1*80.00",
            "AMT*B6*80.00",
        ],
        payment="0.00",
    )
    line = classify_remittance(parse_text(text)).claims[0].service_lines[0]
    assert line.allowed == Decimal("80.00")
    assert line.underpayment is not None
    assert line.underpayment.shortfall == Decimal("15.00")
