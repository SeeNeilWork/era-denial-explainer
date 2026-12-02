"""Domain objects for one 835 remittance.

Amounts are Decimal dollars. Classification fields are filled in by
``classify_remittance`` after parsing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from era_explainer.money import ZERO, add


@dataclass
class Adjustment:
    group: str
    carc: str
    amount: Decimal
    level: str  # "claim" or "service"
    official: str | None = None
    classification: str = ""
    action: str = ""
    reason_label: str = ""
    explanation: str = ""
    contractual: bool = False
    patient_balance: bool = False
    payer_risk: bool = False


@dataclass
class Remark:
    code: str
    qualifier: str
    official: str | None
    plain: str | None
    is_alert: bool


@dataclass
class Underpayment:
    procedure: str
    expected: Decimal
    allowed: Decimal
    shortfall: Decimal
    classification: str
    action: str
    reason_label: str
    explanation: str


@dataclass
class ServiceLine:
    procedure: str
    procedure_label: str | None
    modifier: str | None
    billed: Decimal
    paid: Decimal
    units: int | None
    service_date: date | None
    reported_allowed: Decimal | None
    adjustments: list[Adjustment]
    remarks: list[Remark]
    allowed: Decimal | None = None
    allowed_basis: str = ""
    patient_responsibility: Decimal = ZERO
    underpayment: Underpayment | None = None

    @property
    def adjustment_total(self) -> Decimal:
        return add([item.amount for item in self.adjustments])


@dataclass
class Claim:
    patient_control_number: str
    status_code: str
    status_label: str
    filing_indicator: str | None
    filing_indicator_label: str | None
    billed: Decimal
    paid: Decimal
    patient_responsibility_reported: Decimal | None
    icn: str | None
    patient_name: str
    patient_id: str | None
    rendering_provider: str | None
    rendering_npi: str | None
    statement_date: date | None
    service_lines: list[ServiceLine]
    adjustments: list[Adjustment] = field(default_factory=list)

    def all_adjustments(self) -> list[Adjustment]:
        items = list(self.adjustments)
        for line in self.service_lines:
            items.extend(line.adjustments)
        return items

    @property
    def adjustment_total(self) -> Decimal:
        return add([item.amount for item in self.all_adjustments()])

    @property
    def patient_responsibility(self) -> Decimal:
        return add(
            [item.amount for item in self.all_adjustments() if item.group == "PR"]
        )

    @property
    def balance_delta(self) -> Decimal:
        """Billed minus paid minus every adjustment. Zero means the claim ties."""
        return (self.billed - self.paid - self.adjustment_total).quantize(Decimal("0.01"))


@dataclass
class Remittance:
    source_name: str
    payer: str
    payer_id: str | None
    payer_address: str | None
    payer_city: str | None
    payer_state: str | None
    payer_zip: str | None
    payee: str
    payee_id: str | None
    payment_amount: Decimal
    payment_date: date | None
    payment_method: str | None
    trace_number: str | None
    claims: list[Claim]
    warnings: list[str] = field(default_factory=list)

    @property
    def billed(self) -> Decimal:
        return add([claim.billed for claim in self.claims])

    @property
    def paid(self) -> Decimal:
        return add([claim.paid for claim in self.claims])
