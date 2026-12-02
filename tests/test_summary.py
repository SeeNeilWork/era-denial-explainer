"""Summary math for the ten synthetic remittances."""

from __future__ import annotations

from decimal import Decimal

from era_explainer.catalog import load_all_samples, load_sample, CATALOG
from era_explainer.summarize import summarize


def _money(text: str) -> Decimal:
    return Decimal(text)


def test_portfolio_totals():
    summary = summarize(load_all_samples())
    assert summary.billed == _money("1650.00")
    assert summary.paid == _money("466.00")
    assert summary.contractual == _money("370.00")
    assert summary.patient_balance == _money("99.00")
    assert summary.denial_at_risk == _money("715.00")
    assert summary.underpayment_at_risk == _money("40.00")
    assert summary.money_at_risk == _money("755.00")
    assert summary.unclassified == _money("0.00")
    # The four buckets that explain billed charges. Underpayment is not one of them.
    assert (
        summary.paid
        + summary.contractual
        + summary.patient_balance
        + summary.denial_at_risk
        == summary.billed
    )


def test_money_at_risk_by_reason():
    summary = summarize(load_all_samples())
    assert [(row.reason, row.amount, row.count) for row in summary.at_risk_by_reason] == [
        ("CARC 16 missing or invalid information", _money("220.00"), 1),
        ("CARC 29 timely filing", _money("210.00"), 1),
        ("CARC 18 duplicate", _money("150.00"), 1),
        ("CARC 197 authorization absent", _money("90.00"), 1),
        ("CARC 97 included in another service", _money("45.00"), 1),
        ("Possible underpayment vs fake fee schedule", _money("40.00"), 1),
    ]


def test_money_at_risk_by_payer():
    summary = summarize(load_all_samples())
    assert [
        (row.payer, row.billed, row.paid, row.money_at_risk, row.patient_balance)
        for row in summary.at_risk_by_payer
    ] == [
        ("FAKE RIVER HEALTH PLAN", _money("540.00"), _money("190.00"), _money("265.00"), _money("0.00")),
        ("FAKE CEDAR COMMERCIAL", _money("250.00"), _money("0.00"), _money("210.00"), _money("40.00")),
        ("FAKE PINES HMO", _money("330.00"), _money("36.00"), _money("150.00"), _money("59.00")),
        ("FAKE HARBOR PPO", _money("530.00"), _money("240.00"), _money("130.00"), _money("0.00")),
    ]


def test_patient_balance_is_not_in_the_risk_chart():
    summary = summarize(load_all_samples())
    assert [(row.reason, row.amount) for row in summary.patient_by_reason] == [
        ("CARC 1 deductible", _money("50.00")),
        ("CARC 96 non-covered", _money("40.00")),
        ("CARC 2 coinsurance", _money("9.00")),
    ]
    risk_reasons = {row.reason for row in summary.at_risk_by_reason}
    assert "CARC 1 deductible" not in risk_reasons
    assert "CARC 96 non-covered" not in risk_reasons


def test_worklist_is_sorted_and_omits_write_offs():
    summary = summarize(load_all_samples())
    amounts = [item.amount for item in summary.worklist]
    assert amounts == sorted(amounts, reverse=True)
    assert amounts == [
        _money("220.00"),
        _money("210.00"),
        _money("150.00"),
        _money("90.00"),
        _money("50.00"),
        _money("45.00"),
        _money("40.00"),
        _money("40.00"),
        _money("9.00"),
    ]
    assert [item.action for item in summary.worklist] == [
        "correct and rebill",
        "review",
        "review",
        "review",
        "bill the patient",
        "review",
        "bill the patient",
        "review",
        "bill the patient",
    ]
    assert all(item.action != "write off" for item in summary.worklist)
    under = [item for item in summary.worklist if item.procedure == "99214" and item.amount == _money("40.00")]
    assert len(under) == 1
    assert under[0].classification == "possible underpayment"
    assert under[0].patient == "Skyler Sample"


def test_clean_payment_has_an_empty_worklist():
    spec = next(item for item in CATALOG if item.filename.startswith("01_"))
    summary = summarize([load_sample(spec)])
    assert summary.worklist == []
    assert summary.money_at_risk == _money("0.00")
    assert summary.paid == summary.billed == _money("95.00")


def test_bundling_file_risk_is_only_the_injection():
    spec = next(item for item in CATALOG if item.filename.startswith("10_"))
    summary = summarize([load_sample(spec)])
    assert summary.money_at_risk == _money("45.00")
    assert summary.paid == _money("95.00")
    assert summary.contractual == _money("85.00")
    assert [item.procedure for item in summary.worklist] == ["96372"]
    assert summary.worklist[0].patient == "Emerson Sample"
