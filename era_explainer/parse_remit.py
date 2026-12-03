"""Read one 835 file into claims, service lines, and adjustments.

Structure (payer, payee, payment, claims, service lines, remarks, AMT*B6)
comes from edi-835-parser 1.8.0, MIT license, by Keiron Stoddart and
published by Senscio Systems:

https://github.com/keiron-stoddart/edi-835-parser

That version keeps only the first reason code on a service-line CAS segment,
and it skips claim-level CAS segments. This module reads every CAS reason
code, at claim level and at service level, and uses those amounts. The
library is still what identifies the claims and the lines those adjustments
belong to.

One transaction set per file. The library does not split a file at ST, so a
file with a second ST is rejected with a RemitParseError instead of being
read as one merged set.
The segment terminator is read from the ISA header when one is present.
"""

from __future__ import annotations

import os
import tempfile
import warnings
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from edi_835_parser import parse as parse_835

from era_explainer.codes import (
    CLAIM_STATUS_LABELS,
    FILING_INDICATOR_LABELS,
    rarc_entry,
)
from era_explainer.fee_schedule import procedure_label
from era_explainer.models import Adjustment, Claim, Remark, Remittance, ServiceLine
from era_explainer.money import ZERO, money, optional_money


class RemitParseError(Exception):
    """The file is not an 835 this app can read."""


def parse_path(path: str | Path) -> Remittance:
    file_path = Path(path)
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise RemitParseError(f"{file_path.name} is not UTF-8 text.") from exc
    except OSError as exc:
        raise RemitParseError(f"Could not read {file_path.name}.") from exc
    return parse_text(text, source_name=file_path.name)


def parse_text(text: str, source_name: str = "upload") -> Remittance:
    text = _normalize_terminator(text.lstrip("\ufeff"))
    if "ST*835" not in text and "ST|835" not in text:
        raise RemitParseError(
            "This file does not contain an ST*835 transaction set."
        )
    if "~" not in text:
        raise RemitParseError(
            "Could not find where the segments end. This app expects segments "
            "to end with ~, or with the terminator declared in a standard "
            "106-character ISA header."
        )
    _require_single_transaction_set(text)
    trace, raw_claims, warnings = _walk_cas(text)
    # edi-835-parser checks required segments lazily, with assert, when a
    # property such as payer or patient is first read. Everything that reads
    # the library objects stays inside this block so those failures surface
    # as RemitParseError instead of a traceback.
    try:
        library_set = _library_transaction(text)
        remit = _build_remittance(
            library_set, raw_claims, trace, warnings, source_name
        )
    except RemitParseError:
        raise
    except Exception as exc:
        raise RemitParseError(_library_failure_message(exc)) from exc
    _add_balance_warnings(remit)
    return remit


def _build_remittance(
    library_set, raw_claims, trace, warnings: list[str], source_name: str
) -> Remittance:
    _require_one_organization(library_set, "payer", "N1*PR")
    _require_one_organization(library_set, "payee", "N1*PE")
    if library_set.financial_information is None:
        raise RemitParseError(
            "This 835 has no payment segment (BPR), so the payment amount and "
            "date are unknown."
        )

    if len(library_set.claims) != len(raw_claims):
        warnings.append(
            "Claim-level and extra CAS reason codes could not be lined up with "
            "the claims the parser returned. Only the adjustments the library "
            "kept are shown, which means claim-level CAS and later reason codes "
            "in one CAS segment may be missing."
        )
        raw_claims = []

    payer = library_set.payer.organization
    payee = library_set.payee.organization
    payment = library_set.financial_information
    payer_address = payer_city = payer_state = payer_zip = None
    if library_set.payer.address is not None:
        payer_address = library_set.payer.address.address
    if library_set.payer.location is not None:
        payer_city = library_set.payer.location.city
        payer_state = library_set.payer.location.state
        payer_zip = library_set.payer.location.zip_code

    claims: list[Claim] = []
    for index, library_claim in enumerate(library_set.claims):
        raw = raw_claims[index] if raw_claims else None
        claims.append(_build_claim(library_claim, raw, warnings))

    return Remittance(
        source_name=source_name,
        payer=str(payer.name),
        payer_id=_id_text(payer.identification_code),
        payer_address=payer_address,
        payer_city=payer_city,
        payer_state=payer_state,
        payer_zip=payer_zip,
        payee=str(payee.name),
        payee_id=_id_text(payee.identification_code),
        payment_amount=money(payment.amount_paid or 0),
        payment_date=_as_date(payment.transaction_date),
        payment_method=str(payment.payment_method) if payment.payment_method else None,
        trace_number=trace,
        claims=claims,
        warnings=warnings,
    )


_ISA_LENGTH = 106


def _normalize_terminator(text: str) -> str:
    """Rewrite the segment terminator declared in ISA to ~.

    edi-835-parser always splits on ~. ISA is fixed width, so the character
    after its 106th position is the file's real terminator. If the file
    declares another terminator and also uses ~ inside the data, rewriting
    would corrupt it, so that case is rejected.
    """
    stripped = text.lstrip()
    if not stripped.startswith("ISA") or len(stripped) < _ISA_LENGTH:
        return text
    separator = stripped[3]
    header = stripped[: _ISA_LENGTH - 1]
    if header.count(separator) != 16:
        return text
    terminator = stripped[_ISA_LENGTH - 1]
    if terminator == "~":
        return text
    if terminator.isalnum() or terminator in (" ", separator):
        raise RemitParseError(
            "The ISA header is not the standard 106 characters, so the segment "
            "terminator could not be read from it."
        )
    if "~" in stripped:
        raise RemitParseError(
            f"The ISA header declares {terminator!r} as the segment terminator, "
            "but the file also contains ~. This app cannot safely read it."
        )
    return stripped.replace(terminator, "~")


def _require_single_transaction_set(text: str) -> None:
    count = sum(1 for segment in _segments(text) if _split(segment)[0].strip() == "ST")
    if count > 1:
        raise RemitParseError(
            f"This file has {count} transaction sets (ST segments). This app "
            "reads one transaction set per file. Split the file so each part "
            "has one ST through SE, and upload each part separately."
        )


def _require_one_organization(library_set, kind: str, segment: str) -> None:
    found = sum(
        1 for item in library_set.organizations if item.organization.type == kind
    )
    if found == 0:
        raise RemitParseError(f"This 835 has no {kind} segment ({segment}).")
    if found > 1:
        raise RemitParseError(
            f"This 835 has {found} {kind} segments ({segment}). Exactly one is expected."
        )


def _library_failure_message(exc: Exception) -> str:
    if isinstance(exc, AssertionError):
        return (
            "This 835 is missing something the parser requires: exactly one "
            "payer (N1*PR), one payee (N1*PE), and a patient (NM1*QC) on each claim."
        )
    if isinstance(exc, IndexError):
        return (
            "A segment is shorter than edi-835-parser expects. The payment "
            "segment (BPR) needs a date in the 16th element."
        )
    return f"This file could not be read as an 835 ({type(exc).__name__})."


def _library_transaction(text: str):
    handle = tempfile.NamedTemporaryFile(
        "w", suffix=".835", delete=False, encoding="utf-8"
    )
    try:
        handle.write(text)
        handle.close()
        # The library warns and skips claim-level CAS. This module reads those
        # segments itself, so the warning is noise.
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message="Identifier: CAS not handled in claim loop.",
            )
            parsed = parse_835(handle.name)
    finally:
        os.unlink(handle.name)
    if not parsed.transaction_sets:
        raise RemitParseError("The parser did not return a transaction set.")
    return parsed.transaction_sets[0]


def _build_claim(library_claim, raw, warnings: list[str]) -> Claim:
    status = library_claim.claim.status
    status_code = str(status.code)
    filing = library_claim.claim.claim_type
    filing_code = str(filing).strip() if filing else None
    patient = library_claim.patient
    rendering = library_claim.rendering_provider
    statement = library_claim.claim_statement_period_start

    use_library_adjustments = raw is None
    if raw is not None and len(raw.service_adjustments) != len(library_claim.services):
        warnings.append(
            f"Claim {library_claim.claim.marker} has a different service-line count "
            "than the CAS reader. Service adjustments fall back to the first reason "
            "code only."
        )
        use_library_adjustments = True

    lines: list[ServiceLine] = []
    for service_index, service in enumerate(library_claim.services):
        if use_library_adjustments:
            adjustments = [_from_library_adjustment(item) for item in service.adjustments]
        else:
            adjustments = [
                _adjustment(group, carc, amount, "service")
                for group, carc, amount in raw.service_adjustments[service_index]
            ]
        lines.append(
            ServiceLine(
                procedure=str(service.service.code),
                procedure_label=procedure_label(str(service.service.code)),
                modifier=_clean(service.service.modifier),
                billed=money(service.service.charge_amount or 0),
                paid=money(service.service.paid_amount or 0),
                units=_units(service.service.billed_units),
                service_date=_service_date(service, statement),
                reported_allowed=_reported_allowed(service),
                adjustments=adjustments,
                remarks=[_remark(item) for item in service.remarks],
            )
        )

    if use_library_adjustments:
        claim_adjustments: list[Adjustment] = []
        reported_pr = None
    else:
        claim_adjustments = [
            _adjustment(group, carc, amount, "claim")
            for group, carc, amount in raw.claim_adjustments
        ]
        reported_pr = raw.patient_responsibility

    return Claim(
        patient_control_number=str(library_claim.claim.marker),
        status_code=status_code,
        status_label=CLAIM_STATUS_LABELS.get(status_code, str(status.description)),
        filing_indicator=filing_code or None,
        filing_indicator_label=FILING_INDICATOR_LABELS.get(filing_code or "", None),
        billed=money(library_claim.claim.charge_amount or 0),
        paid=money(library_claim.claim.paid_amount or 0),
        patient_responsibility_reported=reported_pr,
        icn=_clean(library_claim.claim.icn),
        patient_name=str(patient.name),
        patient_id=_clean(patient.identification_code),
        rendering_provider=str(rendering.name) if rendering is not None else None,
        rendering_npi=_clean(rendering.identification_code) if rendering is not None else None,
        statement_date=_as_date(statement.date) if statement is not None else None,
        service_lines=lines,
        adjustments=claim_adjustments,
    )


def _from_library_adjustment(item) -> Adjustment:
    return _adjustment(
        str(item.group_code.code),
        str(item.reason_code.code),
        money(item.amount or 0),
        "service",
    )


def _adjustment(group: str, carc: str, amount: Decimal, level: str) -> Adjustment:
    return Adjustment(group=group, carc=carc, amount=amount, level=level)


def _remark(item) -> Remark:
    code = str(item.code.code)
    qualifier = str(item.qualifier.code)
    entry = rarc_entry(code) if qualifier == "HE" else None
    return Remark(
        code=code,
        qualifier=qualifier,
        official=entry.official if entry else None,
        plain=entry.plain if entry else None,
        is_alert=entry.is_alert if entry else False,
    )


def _reported_allowed(service) -> Decimal | None:
    amount = service.allowed_amount
    if amount is None:
        return None
    return money(amount)


def _service_date(service, statement) -> date | None:
    if service.service_date is not None:
        return _as_date(service.service_date.date)
    if statement is not None:
        return _as_date(statement.date)
    return None


def _units(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _id_text(value) -> str | None:
    if value is None:
        return None
    return str(value)


def _clean(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _as_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _add_balance_warnings(remit: Remittance) -> None:
    for claim in remit.claims:
        delta = claim.balance_delta
        if delta != ZERO:
            remit.warnings.append(
                f"Claim {claim.patient_control_number} does not balance. "
                f"Billed minus paid minus adjustments is {delta}."
            )
        reported = claim.patient_responsibility_reported
        if reported is not None and reported != claim.patient_responsibility:
            remit.warnings.append(
                f"Claim {claim.patient_control_number} reports patient responsibility "
                f"of {reported} on CLP, but the PR adjustments add up to "
                f"{claim.patient_responsibility}."
            )


class _RawClaim:
    def __init__(self, patient_responsibility: Decimal | None):
        self.patient_responsibility = patient_responsibility
        self.claim_adjustments: list[tuple[str, str, Decimal]] = []
        self.service_adjustments: list[list[tuple[str, str, Decimal]]] = []


def _walk_cas(text: str) -> tuple[str | None, list[_RawClaim], list[str]]:
    """Read TRN, CLP05, and every CAS reason/amount trio."""
    warnings: list[str] = []
    trace: str | None = None
    claims: list[_RawClaim] = []
    current: _RawClaim | None = None
    service_open = False

    for segment in _segments(text):
        elements = _split(segment)
        if not elements or not elements[0].strip():
            continue
        kind = elements[0].strip()
        if kind == "TRN" and trace is None and len(elements) > 2:
            trace = elements[2].strip() or None
        elif kind == "CLP":
            reported = optional_money(elements[5]) if len(elements) > 5 else None
            current = _RawClaim(reported)
            claims.append(current)
            service_open = False
        elif kind == "SVC":
            if current is None:
                warnings.append("A service line appeared before any claim and was skipped.")
                continue
            current.service_adjustments.append([])
            service_open = True
        elif kind == "CAS":
            trios = _cas_trios(elements, warnings)
            if current is None:
                warnings.append("An adjustment appeared before any claim and was skipped.")
                continue
            if not service_open:
                current.claim_adjustments.extend(trios)
            else:
                current.service_adjustments[-1].extend(trios)
    return trace, claims, warnings


def _cas_trios(elements: list[str], warnings: list[str]) -> list[tuple[str, str, Decimal]]:
    """CAS repeats reason, amount, quantity up to six times. Quantity is ignored."""
    if len(elements) < 4:
        warnings.append("A CAS segment was too short and was skipped.")
        return []
    group = elements[1].strip().upper()
    trios: list[tuple[str, str, Decimal]] = []
    index = 2
    while index < len(elements):
        reason = elements[index].strip().upper() if index < len(elements) else ""
        amount_raw = elements[index + 1].strip() if index + 1 < len(elements) else ""
        if reason == "" and amount_raw == "":
            break
        if reason and amount_raw:
            try:
                trios.append((group, reason, money(amount_raw)))
            except InvalidOperation:
                warnings.append(
                    f"Skipped CAS reason {reason} because {amount_raw!r} is not an amount."
                )
        index += 3
    return trios


def _segments(text: str) -> list[str]:
    pieces = []
    for raw in text.split("~"):
        segment = raw.strip()
        if segment:
            pieces.append(segment)
    return pieces


def _split(segment: str) -> list[str]:
    # Same delimiter choice as edi-835-parser: whichever of * and | splits more.
    if segment.count("|") > segment.count("*"):
        return segment.split("|")
    return segment.split("*")
