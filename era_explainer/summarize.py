"""Roll a set of remittances into money at risk and a worklist.

Money at risk is:

- likely-denial adjustments the payer did not assign to the patient
  (group CO, OA, or PI), plus
- the shortfall when a line's allowed amount is below the fake fee schedule.

It is not the patient balance, and it is not the contractual write-off.
An underpayment shortfall is already inside the paid amount or the
contractual adjustment. It is not a second copy of those dollars, and it
is not added on top of billed charges.

The worklist is the actionable rows, largest dollars first. Contractual
write-offs are left off it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from era_explainer.classify import UNDERPAYMENT_LABEL, WRITE_OFF
from era_explainer.models import Adjustment, Remittance, Underpayment
from era_explainer.money import ZERO, add


@dataclass(frozen=True)
class WorkItem:
    amount: Decimal
    action: str
    payer: str
    claim_id: str
    patient: str
    procedure: str
    reason_label: str
    classification: str
    explanation: str
    source_name: str


@dataclass(frozen=True)
class ReasonRollup:
    reason: str
    amount: Decimal
    count: int


@dataclass(frozen=True)
class PayerRollup:
    payer: str
    billed: Decimal
    paid: Decimal
    money_at_risk: Decimal
    patient_balance: Decimal


@dataclass
class MoneySummary:
    billed: Decimal = ZERO
    paid: Decimal = ZERO
    contractual: Decimal = ZERO
    patient_balance: Decimal = ZERO
    denial_at_risk: Decimal = ZERO
    underpayment_at_risk: Decimal = ZERO
    unclassified: Decimal = ZERO
    at_risk_by_reason: list[ReasonRollup] = field(default_factory=list)
    at_risk_by_payer: list[PayerRollup] = field(default_factory=list)
    patient_by_reason: list[ReasonRollup] = field(default_factory=list)
    worklist: list[WorkItem] = field(default_factory=list)

    @property
    def money_at_risk(self) -> Decimal:
        return (self.denial_at_risk + self.underpayment_at_risk).quantize(Decimal("0.01"))


def summarize(remittances: list[Remittance]) -> MoneySummary:
    summary = MoneySummary()
    risk_reasons: dict[str, list[Decimal]] = {}
    patient_reasons: dict[str, list[Decimal]] = {}
    payers: dict[str, dict[str, Decimal]] = {}
    work: list[WorkItem] = []

    for remit in remittances:
        bucket = payers.setdefault(
            remit.payer,
            {
                "billed": ZERO,
                "paid": ZERO,
                "risk": ZERO,
                "patient": ZERO,
            },
        )
        for claim in remit.claims:
            summary.billed += claim.billed
            summary.paid += claim.paid
            bucket["billed"] += claim.billed
            bucket["paid"] += claim.paid
            for adjustment in claim.adjustments:
                _add_adjustment(
                    summary,
                    bucket,
                    risk_reasons,
                    patient_reasons,
                    work,
                    remit,
                    claim.patient_control_number,
                    claim.patient_name,
                    "Claim level",
                    adjustment,
                )
            for line in claim.service_lines:
                for adjustment in line.adjustments:
                    _add_adjustment(
                        summary,
                        bucket,
                        risk_reasons,
                        patient_reasons,
                        work,
                        remit,
                        claim.patient_control_number,
                        claim.patient_name,
                        line.procedure,
                        adjustment,
                    )
                if line.underpayment is None:
                    continue
                _add_underpayment(
                    summary,
                    bucket,
                    risk_reasons,
                    work,
                    remit,
                    claim.patient_control_number,
                    claim.patient_name,
                    line.underpayment,
                )

    summary.billed = summary.billed.quantize(Decimal("0.01"))
    summary.paid = summary.paid.quantize(Decimal("0.01"))
    summary.contractual = summary.contractual.quantize(Decimal("0.01"))
    summary.patient_balance = summary.patient_balance.quantize(Decimal("0.01"))
    summary.denial_at_risk = summary.denial_at_risk.quantize(Decimal("0.01"))
    summary.underpayment_at_risk = summary.underpayment_at_risk.quantize(Decimal("0.01"))
    summary.unclassified = summary.unclassified.quantize(Decimal("0.01"))
    summary.at_risk_by_reason = _reason_rows(risk_reasons)
    summary.patient_by_reason = _reason_rows(patient_reasons)
    summary.at_risk_by_payer = _payer_rows(payers)
    work.sort(key=lambda item: (-item.amount, item.reason_label, item.claim_id, item.procedure))
    summary.worklist = work
    return summary


def _add_adjustment(
    summary: MoneySummary,
    bucket: dict[str, Decimal],
    risk_reasons: dict[str, list[Decimal]],
    patient_reasons: dict[str, list[Decimal]],
    work: list[WorkItem],
    remit: Remittance,
    claim_id: str,
    patient: str,
    procedure: str,
    adjustment: Adjustment,
) -> None:
    if adjustment.contractual:
        summary.contractual += adjustment.amount
    elif adjustment.patient_balance:
        summary.patient_balance += adjustment.amount
        bucket["patient"] += adjustment.amount
        patient_reasons.setdefault(adjustment.reason_label, []).append(adjustment.amount)
    elif adjustment.payer_risk:
        summary.denial_at_risk += adjustment.amount
        bucket["risk"] += adjustment.amount
        risk_reasons.setdefault(adjustment.reason_label, []).append(adjustment.amount)
    else:
        summary.unclassified += adjustment.amount

    if adjustment.action != WRITE_OFF and adjustment.amount != ZERO:
        work.append(
            WorkItem(
                amount=adjustment.amount,
                action=adjustment.action,
                payer=remit.payer,
                claim_id=claim_id,
                patient=patient,
                procedure=procedure,
                reason_label=adjustment.reason_label,
                classification=adjustment.classification,
                explanation=adjustment.explanation,
                source_name=remit.source_name,
            )
        )


def _add_underpayment(
    summary: MoneySummary,
    bucket: dict[str, Decimal],
    risk_reasons: dict[str, list[Decimal]],
    work: list[WorkItem],
    remit: Remittance,
    claim_id: str,
    patient: str,
    finding: Underpayment,
) -> None:
    summary.underpayment_at_risk += finding.shortfall
    bucket["risk"] += finding.shortfall
    risk_reasons.setdefault(UNDERPAYMENT_LABEL, []).append(finding.shortfall)
    work.append(
        WorkItem(
            amount=finding.shortfall,
            action=finding.action,
            payer=remit.payer,
            claim_id=claim_id,
            patient=patient,
            procedure=finding.procedure,
            reason_label=finding.reason_label,
            classification=finding.classification,
            explanation=finding.explanation,
            source_name=remit.source_name,
        )
    )


def _reason_rows(groups: dict[str, list[Decimal]]) -> list[ReasonRollup]:
    rows = [
        ReasonRollup(reason=reason, amount=add(amounts), count=len(amounts))
        for reason, amounts in groups.items()
    ]
    rows.sort(key=lambda row: (-row.amount, row.reason))
    return rows


def _payer_rows(payers: dict[str, dict[str, Decimal]]) -> list[PayerRollup]:
    rows = [
        PayerRollup(
            payer=payer,
            billed=amounts["billed"].quantize(Decimal("0.01")),
            paid=amounts["paid"].quantize(Decimal("0.01")),
            money_at_risk=amounts["risk"].quantize(Decimal("0.01")),
            patient_balance=amounts["patient"].quantize(Decimal("0.01")),
        )
        for payer, amounts in payers.items()
    ]
    rows.sort(key=lambda row: (-row.money_at_risk, row.payer))
    return rows
