"""The synthetic 835 files shipped with the demo."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from era_explainer.classify import classify_remittance
from era_explainer.models import Remittance
from era_explainer.parse_remit import parse_path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = ROOT / "samples"


@dataclass(frozen=True)
class SampleSpec:
    filename: str
    title: str
    scenario: str


CATALOG: list[SampleSpec] = [
    SampleSpec(
        "01_clean_payment.835",
        "Clean payment",
        "Paid in full. No adjustment.",
    ),
    SampleSpec(
        "02_contractual_adjustment.835",
        "Contractual adjustment",
        "CO-45 write-off down to the fake fee schedule. Nothing to appeal.",
    ),
    SampleSpec(
        "03_deductible_coinsurance.835",
        "Deductible and coinsurance",
        "Allowed amount matches the fake schedule. The patient owes deductible and coinsurance.",
    ),
    SampleSpec(
        "04_timely_filing.835",
        "Timely filing denial",
        "CARC 29. The service date is more than a year before the payment date.",
    ),
    SampleSpec(
        "05_missing_information.835",
        "Missing information",
        "CARC 16 with a missing diagnosis and an unprocessable-claim remark.",
    ),
    SampleSpec(
        "06_authorization_denial.835",
        "Authorization denial",
        "CARC 197. The remark says the authorization number is missing or invalid.",
    ),
    SampleSpec(
        "07_duplicate.835",
        "Duplicate claim",
        "CARC 18 with group OA, which is the group X12 specifies for a duplicate.",
    ),
    SampleSpec(
        "08_noncovered_service.835",
        "Non-covered service",
        "CARC 96 with group PR, so the payer assigned the balance to the patient.",
    ),
    SampleSpec(
        "09_underpayment.835",
        "Underpayment",
        "CO-45 is larger than the fake schedule. The write-off and the shortfall are separate.",
    ),
    SampleSpec(
        "10_partial_bundling.835",
        "Partial denial, bundled injection",
        "The visit is paid. The injection administration is denied with CARC 97 and remark M14.",
    ),
]


def load_sample(spec: SampleSpec) -> Remittance:
    return classify_remittance(parse_path(SAMPLES_DIR / spec.filename))


def load_all_samples() -> list[Remittance]:
    return [load_sample(spec) for spec in CATALOG]
