"""A deliberately fake fee schedule used only to flag possible underpayments.

These rates are not a payer contract, not a Medicare fee schedule, and not
usual-and-customary charges. Procedure labels are short names for the demo.
They are not AMA CPT long descriptors.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class ProcedureRate:
    code: str
    label: str
    expected_allowed: Decimal


FAKE_FEE_SCHEDULE_NOTE = (
    "Synthetic rates for this demo. They are not a payer contract, not a "
    "Medicare fee schedule, and not usual-and-customary charges."
)

PROCEDURE_LABEL_NOTE = (
    "Short names for the demo. They are not AMA CPT descriptors."
)

# Expected allowed amounts, not billed charges.
PROCEDURES: dict[str, ProcedureRate] = {
    "99213": ProcedureRate("99213", "Office visit, established patient, level 3", Decimal("95.00")),
    "99214": ProcedureRate("99214", "Office visit, established patient, level 4", Decimal("140.00")),
    "99203": ProcedureRate("99203", "Office visit, new patient, level 3", Decimal("150.00")),
    "71046": ProcedureRate("71046", "Chest x-ray, 2 views", Decimal("42.00")),
    "96372": ProcedureRate("96372", "Injection administration", Decimal("25.00")),
    "87880": ProcedureRate("87880", "Rapid strep test", Decimal("16.00")),
}


def procedure_label(code: str) -> str | None:
    item = PROCEDURES.get(code)
    return item.label if item else None


def expected_allowed(code: str) -> Decimal | None:
    item = PROCEDURES.get(code)
    return item.expected_allowed if item else None
