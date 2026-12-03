"""Parsing tests, including the CAS gaps in edi-835-parser 1.8.0."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from edi_835_parser import parse as library_parse

from era_explainer.catalog import CATALOG, SAMPLES_DIR, load_all_samples
from era_explainer.money import money
from era_explainer.parse_remit import RemitParseError, parse_path, parse_text
from tests.edi_factory import remittance

ROOT = Path(__file__).resolve().parents[1]


def test_catalog_files_exist():
    names = [spec.filename for spec in CATALOG]
    assert len(names) == 10
    assert names == sorted(names)
    for spec in CATALOG:
        assert (SAMPLES_DIR / spec.filename).is_file()


def test_every_sample_parses_and_balances():
    remittances = load_all_samples()
    assert len(remittances) == 10
    for remit in remittances:
        assert remit.warnings == []
        assert remit.payee == "FAKE NORTH CLINIC"
        assert remit.payee_id == "9990000001"
        assert remit.payer.startswith("FAKE ")
        assert remit.payment_amount == remit.paid
        assert "SAMPLE" in remit.payer_address
        for claim in remit.claims:
            assert claim.balance_delta == Decimal("0.00")
            assert claim.patient_name.endswith("Sample")
            assert claim.patient_id.startswith("FAKE")
            assert claim.rendering_npi == "9990000002"
            if claim.patient_responsibility_reported is not None:
                assert claim.patient_responsibility_reported == claim.patient_responsibility
            for line in claim.service_lines:
                line_delta = line.billed - line.paid - line.adjustment_total
                assert line_delta == Decimal("0.00")


def test_sample_transaction_counts_match_se():
    for spec in CATALOG:
        text = (SAMPLES_DIR / spec.filename).read_text(encoding="utf-8")
        segments = [piece.strip() for piece in text.split("~") if piece.strip()]
        start = next(index for index, segment in enumerate(segments) if segment.startswith("ST*"))
        end = next(index for index, segment in enumerate(segments) if segment.startswith("SE*"))
        se_count = int(segments[end].split("*")[1])
        assert se_count == end - start + 1
        assert segments[0].endswith("*T*:")


def test_deductible_file_keeps_both_patient_reasons():
    remit = next(item for item in load_all_samples() if item.source_name.startswith("03_"))
    line = remit.claims[0].service_lines[0]
    pairs = [(item.group, item.carc, item.amount) for item in line.adjustments]
    assert pairs == [
        ("CO", "45", Decimal("85.00")),
        ("PR", "1", Decimal("50.00")),
        ("PR", "2", Decimal("9.00")),
    ]
    assert line.reported_allowed == Decimal("95.00")
    assert line.allowed == Decimal("95.00")
    assert remit.claims[0].patient_responsibility == Decimal("59.00")


def test_library_drops_the_second_reason_in_one_cas_segment(tmp_path):
    """Documents why this app does not use the library's CAS amounts alone.

    edi-835-parser 1.8.0 stores one reason and one amount per CAS segment.
    If a later release keeps every trio, this test should be updated and the
    supplement in parse_remit.py can be reconsidered.
    """
    path = SAMPLES_DIR / "03_deductible_coinsurance.835"
    parsed = library_parse(str(path))
    adjustments = parsed.transaction_sets[0].claims[0].services[0].adjustments
    codes = [item.reason_code.code for item in adjustments]
    assert codes == ["45", "1"]
    assert "2" not in codes


def test_claim_level_cas_is_kept_and_not_copied_onto_the_line():
    text = remittance(
        [
            "CLP*FAKE-CLM-2001*4*100.00*0.00*0.00*CI*FAKEICN2001",
            "CAS*CO*29*100.00",
            "NM1*QC*1*SAMPLE*TAYLOR****MI*FAKE2001",
            "NM1*82*1*SAMPLE*ALEX****XX*9990000002",
            "SVC*HC:99203*100.00*0.00**1",
            "DTM*472*20240601",
        ]
    )
    remit = parse_text(text, source_name="claim-level.835")
    claim = remit.claims[0]
    assert [(item.carc, item.amount, item.level) for item in claim.adjustments] == [
        ("29", Decimal("100.00"), "claim")
    ]
    assert claim.service_lines[0].adjustments == []
    assert claim.balance_delta == Decimal("0.00")
    assert remit.trace_number == "FAKECHECK9001"


def test_cas_quantity_does_not_swallow_the_next_reason():
    text = remittance(
        [
            "CLP*FAKE-CLM-2002*1*15.00*0.00*0.00*CI*FAKEICN2002",
            "NM1*QC*1*SAMPLE*TAYLOR****MI*FAKE2002",
            "SVC*HC:99213*15.00*0.00**1",
            "CAS*CO*45*10.00*1*97*5.00*1",
        ],
        payment="0.00",
    )
    line = parse_text(text).claims[0].service_lines[0]
    assert [(item.carc, item.amount) for item in line.adjustments] == [
        ("45", Decimal("10.00")),
        ("97", Decimal("5.00")),
    ]


def test_three_patient_reasons_in_one_segment():
    text = remittance(
        [
            "CLP*FAKE-CLM-2003*1*100.00*30.00*70.00*CI*FAKEICN2003",
            "NM1*QC*1*SAMPLE*TAYLOR****MI*FAKE2003",
            "SVC*HC:99213*100.00*30.00**1",
            "CAS*PR*1*40.00**2*10.00**3*20.00",
            "AMT*B6*100.00",
        ],
        payment="30.00",
    )
    line = parse_text(text).claims[0].service_lines[0]
    assert [(item.carc, item.amount) for item in line.adjustments] == [
        ("1", Decimal("40.00")),
        ("2", Decimal("10.00")),
        ("3", Decimal("20.00")),
    ]


def test_garbage_is_rejected(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("this is not an 835\n", encoding="utf-8")
    with pytest.raises(RemitParseError):
        parse_path(path)


_SIMPLE_CLAIM = [
    "CLP*FAKE-CLM-2101*1*100.00*60.00*40.00*CI*FAKEICN2101",
    "NM1*QC*1*SAMPLE*TAYLOR****MI*FAKE2101",
    "SVC*HC:99213*100.00*60.00**1",
    "CAS*PR*1*40.00",
    "AMT*B6*100.00",
]


def _simple_remittance() -> str:
    return remittance(_SIMPLE_CLAIM, payment="60.00")


def _assert_readable(error: pytest.ExceptionInfo) -> str:
    message = str(error.value)
    assert message.strip()
    assert "Traceback" not in message
    assert "AssertionError" not in message
    return message


def test_missing_payer_is_a_clear_error():
    text = _simple_remittance().replace("N1*PR*FAKE TEST PLAN*XV*99909~\n", "")
    assert "N1*PR" not in text
    with pytest.raises(RemitParseError) as error:
        parse_text(text)
    assert "payer" in _assert_readable(error)
    assert "N1*PR" in str(error.value)


def test_st_and_se_only_is_a_clear_error():
    with pytest.raises(RemitParseError) as error:
        parse_text("ST*835*0001~\nSE*2*0001~\n")
    _assert_readable(error)


def test_terminator_declared_in_isa_is_used():
    text = _simple_remittance().replace("~", "!")
    assert "~" not in text
    remit = parse_text(text)
    assert remit.payer == "FAKE TEST PLAN"
    assert remit.claims[0].service_lines[0].paid == Decimal("60.00")
    assert [(item.carc, item.amount) for item in remit.claims[0].service_lines[0].adjustments] == [
        ("1", Decimal("40.00"))
    ]


def test_other_terminator_without_isa_is_a_clear_error():
    lines = _simple_remittance().replace("~", "!").splitlines()
    text = "\n".join(line for line in lines if not line.startswith("ISA*"))
    with pytest.raises(RemitParseError) as error:
        parse_text(text)
    assert "segments end" in _assert_readable(error)


def test_two_transaction_sets_are_rejected():
    lines = _simple_remittance().splitlines()
    st = next(index for index, line in enumerate(lines) if line.startswith("ST*"))
    se = next(index for index, line in enumerate(lines) if line.startswith("SE*"))
    second = [line.replace("9001", "9002") for line in lines[st : se + 1]]
    text = "\n".join(lines[: se + 1] + second + lines[se + 1 :])
    with pytest.raises(RemitParseError) as error:
        parse_text(text)
    message = _assert_readable(error)
    assert "2 transaction sets" in message
    assert "one transaction set per file" in message


def test_library_assertion_becomes_remit_parse_error():
    """A claim with no NM1*QC patient trips an assert inside the library."""
    text = remittance(
        [
            "CLP*FAKE-CLM-2102*1*100.00*100.00*0.00*CI*FAKEICN2102",
            "SVC*HC:99213*100.00*100.00**1",
        ],
        payment="100.00",
    )
    with pytest.raises(RemitParseError) as error:
        parse_text(text)
    _assert_readable(error)


def test_money_rounds_half_up():
    assert money("10.005") == Decimal("10.01")
    assert money(10) == Decimal("10.00")
