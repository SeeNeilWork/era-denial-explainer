"""Turn each adjustment into a class, a next action, and a reason.

The four classes the work queue uses are contractual reduction, patient
responsibility, likely denial, and possible underpayment. A fifth label,
unclassified, is used when this app does not have a checked rule. Guessing
would be worse than saying so.

Underpayment is not a CARC. It is a comparison of the payer's allowed amount
to the fake fee schedule in ``fee_schedule.py``. A denied line is not also
called an underpayment.

Suggested actions are rules of thumb from the group code and the CARC.
They are not an appeal decision.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from era_explainer.codes import GROUP_NAMES, carc_entry
from era_explainer.fee_schedule import expected_allowed
from era_explainer.models import Adjustment, Claim, Remittance, ServiceLine, Underpayment
from era_explainer.money import add, format_money

CONTRACTUAL = "contractual reduction"
PATIENT = "patient responsibility"
DENIAL = "likely denial"
UNDERPAYMENT = "possible underpayment"
UNCLASSIFIED = "unclassified"

APPEAL = "appeal"
REBILL = "correct and rebill"
BILL = "bill the patient"
WRITE_OFF = "write off"
REVIEW = "review"

COST_SHARE_CARCS = {"1", "2", "3"}
REVERSAL_STATUS = "22"  # CLP02: reversal of previous payment
UNDERPAYMENT_LABEL = "Possible underpayment vs fake fee schedule"

_NEGATIVE = (
    " The amount is negative, which usually means a reversal of an earlier "
    "adjustment. Confirm the original payment before you follow the suggestion."
)


@dataclass(frozen=True)
class Decision:
    classification: str
    action: str
    reason_label: str
    explanation: str
    contractual: bool = False
    patient_balance: bool = False
    payer_risk: bool = False


def _label(carc: str) -> str:
    entry = carc_entry(carc)
    if entry:
        return entry.short_label
    return f"CARC {carc} not in the local list"


def _unclassified(carc: str, explanation: str) -> Decision:
    return Decision(
        classification=UNCLASSIFIED,
        action=REVIEW,
        reason_label=f"CARC {carc} needs a manual look",
        explanation=explanation,
    )


def _known_but_wrong_group(carc: str, group: str) -> Decision:
    official = carc_entry(carc)
    official_text = official.official if official else "no stored X12 description"
    group_name = GROUP_NAMES.get(group, group or "blank")
    return _unclassified(
        carc,
        (
            f"CARC {carc} is on this app's list ({official_text}), but there is no "
            f"rule for it with group {group} ({group_name}). Review it before you "
            "write it off or bill the patient."
        ),
    )


def _unknown(carc: str) -> Decision:
    return _unclassified(
        carc,
        (
            f"CARC {carc} is not in the small list this app describes. That list was "
            f"copied from the X12 code lists on December 2, 2026, and only codes "
            "checked against that list are explained. Look the code up at x12.org "
            "before you write it off, bill the patient, or appeal."
        ),
    )


def _cost_share(carc: str, word: str) -> Decision:
    return Decision(
        classification=PATIENT,
        action=BILL,
        reason_label=_label(carc),
        explanation=(
            f"CARC {carc} is the patient's {word}. Group PR assigns it to the "
            "patient. Bill the patient. This is not a denial and not a write-off."
        ),
        patient_balance=True,
    )


def _denial(
    carc: str,
    group: str,
    action: str,
    explanation: str,
) -> Decision:
    patient_balance = group == "PR"
    payer_risk = group in {"CO", "OA", "PI"} and not patient_balance
    if group == "PR" and action != BILL:
        explanation += (
            " The group code is PR, so the payer also assigned the dollars to the "
            "patient. Confirm that before you bill the patient."
        )
    if group == "CO" and "Do not bill the patient" not in explanation:
        explanation += " Do not bill the patient for a CO adjustment."
    return Decision(
        classification=DENIAL,
        action=action,
        reason_label=_label(carc),
        explanation=explanation,
        patient_balance=patient_balance,
        payer_risk=payer_risk,
    )


def classify_adjustment(group: str, carc: str, amount: Decimal) -> Decision:
    """Classify one CAS adjustment. ``amount`` only changes the reversal note."""
    group = (group or "").strip().upper()
    carc = (carc or "").strip().upper()
    decision = _decide(group, carc)
    if amount < 0:
        decision = Decision(
            classification=decision.classification,
            action=decision.action,
            reason_label=decision.reason_label,
            explanation=decision.explanation + _NEGATIVE,
            contractual=decision.contractual,
            patient_balance=decision.patient_balance,
            payer_risk=decision.payer_risk,
        )
    return decision


def _decide(group: str, carc: str) -> Decision:
    if carc_entry(carc) is None:
        return _unknown(carc)

    if carc in COST_SHARE_CARCS:
        if group != "PR":
            word = {"1": "deductible", "2": "coinsurance", "3": "copay"}[carc]
            return _unclassified(
                carc,
                (
                    f"CARC {carc} means {word}, which is normally patient responsibility "
                    f"(group PR). This adjustment uses group {group or 'blank'}, so the "
                    "payer did not assign it the usual way. Do not automatically bill "
                    "the patient or write it off."
                ),
            )
        return _cost_share(carc, {"1": "deductible", "2": "coinsurance", "3": "copay"}[carc])

    if carc == "45":
        if group == "CO":
            return Decision(
                classification=CONTRACTUAL,
                action=WRITE_OFF,
                reason_label=_label(carc),
                explanation=(
                    "The payer priced this line below the billed charge. CARC 45 means "
                    "the charge exceeds the fee schedule or the contract. Group CO means "
                    "the payer assigned the difference to the provider as a contractual "
                    "write-off, not to the patient. Write it off. If a real contract rate "
                    "is higher than what the payer allowed, that gap is the separate "
                    "underpayment check, not a reason to bill the patient for this adjustment."
                ),
                contractual=True,
            )
        if group == "PR":
            return Decision(
                classification=PATIENT,
                action=BILL,
                reason_label=_label(carc),
                explanation=(
                    "CARC 45 is the amount over the fee schedule or contract. Group PR "
                    "means the payer assigned that difference to the patient. That shows "
                    "up on some out-of-network claims. Bill the patient only if the plan "
                    "and the contract actually allow balance billing."
                ),
                patient_balance=True,
            )
        if group == "PI":
            return _unclassified(
                carc,
                (
                    "CARC 45 is a fee-schedule or contract difference, which X12 says to "
                    "send with group CO or PR. This adjustment uses group PI (payer "
                    "initiated reduction). Do not treat it as an automatic write-off or "
                    "as patient responsibility until you know which rule the payer used."
                ),
            )
        if group == "OA":
            return _unclassified(
                carc,
                (
                    "CARC 45 is a fee-schedule or contract difference, which X12 says to "
                    "send with group CO or PR. This adjustment uses group OA. Review it "
                    "before you write it off or bill the patient."
                ),
            )
        return _known_but_wrong_group(carc, group)

    if carc == "59" and group == "CO":
        return Decision(
            classification=CONTRACTUAL,
            action=WRITE_OFF,
            reason_label=_label(carc),
            explanation=(
                "CARC 59 is a reduction for multiple or concurrent procedures, such as "
                "a second procedure paid at a lower rate. Group CO makes it a contractual "
                "write-off. Write it off unless the payer reduced the wrong line."
            ),
            contractual=True,
        )

    if carc == "253" and group == "CO":
        return Decision(
            classification=CONTRACTUAL,
            action=WRITE_OFF,
            reason_label=_label(carc),
            explanation=(
                "CARC 253 is the federal sequestration reduction. Group CO means the "
                "provider writes it off. It is not a denial and it is not patient responsibility."
            ),
            contractual=True,
        )

    denial_actions = {
        "4": (
            REBILL,
            "CARC 4 means the procedure and the modifier on the line do not go together. "
            "Correct the modifier and rebill.",
        ),
        "16": (
            REBILL,
            "CARC 16 means the claim is missing information or has a billing error. The "
            "remark code on the line says what is wrong. Correct the claim and send it "
            "as a new claim. If remark MA130 is present, the payer is saying the claim "
            "is unprocessable and an appeal is not the path.",
        ),
        "18": (
            REVIEW,
            "CARC 18 means the payer sees this as an exact duplicate of another claim. "
            "X12 says to send this code with group OA, except where workers' compensation "
            "rules require CO. Do not rebill it. Find the original. If the original was "
            "paid, write this one off. It is not new money. Appeal only if this claim is "
            "not actually a duplicate.",
        ),
        "29": (
            REVIEW,
            "CARC 29 means the payer's time limit for filing has expired. Appeal only if "
            "you can show the claim was filed on time, such as a clearinghouse acceptance "
            "report. If you cannot, write it off. Do not rebill the same claim.",
        ),
        "50": (
            APPEAL,
            "CARC 50 means the payer decided the service was not medically necessary. "
            "Appeal with the record that supports why the service was needed. Do not bill "
            "the patient unless a valid notice process, which this file cannot show, allows it.",
        ),
        "97": (
            REVIEW,
            "CARC 97 means the payer included this service in the payment for another "
            "service it already priced. Read the remark. If the coding and the plan allow "
            "separate payment, appeal with the note. If the bundle is correct, write it off.",
        ),
        "109": (
            REBILL,
            "CARC 109 means this payer says the claim is not its responsibility and should "
            "go to the correct payer. Submit it to the plan that actually covers the patient. "
            "Do not appeal this payer for a benefit it says it does not administer.",
        ),
        "197": (
            REVIEW,
            "CARC 197 means precertification, authorization, or advance notice was not on "
            "the claim. Appeal only if an authorization was obtained and you can attach the "
            "number. If the plan did not require authorization, dispute that with the plan's "
            "rule. If authorization was required and was never obtained, write it off.",
        ),
        "234": (
            REVIEW,
            "CARC 234 means the payer does not pay this procedure on its own. Treat it like "
            "a bundle. If it should have been paid separately, appeal. If the payer is right, "
            "write it off.",
        ),
        "252": (
            REBILL,
            "CARC 252 means the payer wants an attachment or other documentation before it "
            "will finish the claim. Send the documentation with a corrected claim. This is "
            "not an appeal of a coverage decision.",
        ),
    }
    if carc in denial_actions:
        action, explanation = denial_actions[carc]
        if group in {"CR", ""}:
            return _known_but_wrong_group(carc, group)
        return _denial(carc, group, action, explanation)

    if carc in {"96", "204"}:
        return _coverage_denial(carc, group)

    if carc in {"59", "253"}:
        return _known_but_wrong_group(carc, group)

    return _known_but_wrong_group(carc, group)


def _coverage_denial(carc: str, group: str) -> Decision:
    if carc == "96":
        what = "CARC 96 means the payer calls the charge non-covered."
    else:
        what = (
            "CARC 204 means the service, equipment, or drug is not covered under the "
            "patient's current benefit plan."
        )
    if group == "PR":
        return Decision(
            classification=DENIAL,
            action=BILL,
            reason_label=_label(carc),
            explanation=(
                f"{what} Group PR assigns the balance to the patient. Confirm the "
                "exclusion in the plan documents, then bill the patient. If you believe "
                "the service is covered, appeal instead of billing."
            ),
            patient_balance=True,
        )
    if group == "CO":
        return Decision(
            classification=DENIAL,
            action=REVIEW,
            reason_label=_label(carc),
            explanation=(
                f"{what} Group CO assigns the amount to the provider. Do not bill the "
                "patient. If the service is covered, appeal. If it is not covered and "
                "the provider is liable, write it off."
            ),
            payer_risk=True,
        )
    if group in {"OA", "PI"}:
        return Decision(
            classification=DENIAL,
            action=REVIEW,
            reason_label=_label(carc),
            explanation=(
                f"{what} Group {group} is not patient responsibility, so do not bill "
                "the patient on this adjustment alone. Confirm the benefit, then appeal "
                "or write it off."
            ),
            payer_risk=True,
        )
    return _known_but_wrong_group(carc, group)


def _apply(adjustment: Adjustment) -> None:
    decision = classify_adjustment(adjustment.group, adjustment.carc, adjustment.amount)
    entry = carc_entry(adjustment.carc)
    adjustment.official = entry.official if entry else None
    adjustment.classification = decision.classification
    adjustment.action = decision.action
    adjustment.reason_label = decision.reason_label
    adjustment.explanation = decision.explanation
    adjustment.contractual = decision.contractual
    adjustment.patient_balance = decision.patient_balance
    adjustment.payer_risk = decision.payer_risk


def line_allowed(line: ServiceLine) -> tuple[Decimal, str]:
    """Payer allowed amount, and a sentence saying where it came from.

    Reported AMT*B6 wins. Otherwise allowed is paid plus deductible,
    coinsurance, and copay. Non-covered PR amounts (CARC 96 or 204) are not
    treated as allowed dollars.
    """
    if line.reported_allowed is not None:
        return line.reported_allowed, (
            "Allowed amount is AMT*B6, the figure the payer reported on the service line."
        )
    cost_share = add(
        [
            item.amount
            for item in line.adjustments
            if item.group == "PR" and item.carc in COST_SHARE_CARCS and item.amount > 0
        ]
    )
    return line.paid + cost_share, (
        "No AMT*B6 on the line. Allowed is paid plus deductible, coinsurance, and "
        "copay (CARC 1, 2, and 3)."
    )


def _line_is_denied(line: ServiceLine, claim: Claim) -> bool:
    if line.paid > 0:
        return False
    if any(item.classification == DENIAL and item.amount > 0 for item in line.adjustments):
        return True
    if not line.adjustments and any(
        item.classification == DENIAL and item.amount > 0 for item in claim.adjustments
    ):
        return True
    return False


def find_underpayment(line: ServiceLine, claim: Claim) -> Underpayment | None:
    """Flag a paid-or-allowed line that sits below the fake fee schedule.

    A denial is not an underpayment. Neither is a reversal (claim status 22,
    or a negative paid or allowed amount): comparing a takeback to the
    schedule would report the whole reversed amount as a shortfall. The fake
    schedule is not a contract.
    """
    expected = expected_allowed(line.procedure)
    if expected is None or line.allowed is None:
        return None
    if claim.status_code == REVERSAL_STATUS or line.paid < 0 or line.allowed < 0:
        return None
    if _line_is_denied(line, claim):
        return None
    shortfall = (expected - line.allowed).quantize(Decimal("0.01"))
    if shortfall <= 0:
        return None
    return Underpayment(
        procedure=line.procedure,
        expected=expected,
        allowed=line.allowed,
        shortfall=shortfall,
        classification=UNDERPAYMENT,
        action=REVIEW,
        reason_label=UNDERPAYMENT_LABEL,
        explanation=(
            f"The payer allowed {format_money(line.allowed)} for {line.procedure}. "
            f"The fake fee schedule in this app has {format_money(expected)}, which is "
            f"{format_money(shortfall)} higher. That schedule is made up for the demo. "
            "It is not a contract and not a Medicare rate. Review the real contract "
            "rate before you call this an underpayment or ask the payer for more money."
        ),
    )


def classify_remittance(remit: Remittance) -> Remittance:
    """Fill classification fields. Returns the same remittance."""
    for claim in remit.claims:
        for adjustment in claim.adjustments:
            _apply(adjustment)
        for line in claim.service_lines:
            for adjustment in line.adjustments:
                _apply(adjustment)
            line.patient_responsibility = add(
                [item.amount for item in line.adjustments if item.group == "PR"]
            )
            allowed, basis = line_allowed(line)
            line.allowed = allowed
            line.allowed_basis = basis
            line.underpayment = find_underpayment(line, claim)
            _warn_allowed_mismatch(remit, claim, line)
    return remit


def _positive_cost_share(line: ServiceLine) -> Decimal:
    return add(
        [
            item.amount
            for item in line.adjustments
            if item.group == "PR" and item.carc in COST_SHARE_CARCS and item.amount > 0
        ]
    )


def _warn_allowed_mismatch(remit: Remittance, claim: Claim, line: ServiceLine) -> None:
    if line.reported_allowed is None:
        return
    built = line.paid + _positive_cost_share(line)
    # Denials often report allowed of zero while PR non-covered sits beside it.
    # That is not a mismatch of the cost-share formula.
    if any(item.classification == DENIAL for item in line.adjustments):
        return
    if built != line.reported_allowed:
        remit.warnings.append(
            f"Claim {claim.patient_control_number} procedure {line.procedure}: "
            f"AMT*B6 is {format_money(line.reported_allowed)}, but paid plus "
            f"deductible, coinsurance, and copay is {format_money(built)}."
        )
