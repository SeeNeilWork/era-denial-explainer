"""CARC, RARC, and group-code text used by the explainer.

Official wording is copied from the X12 external code lists retrieved on
December 2, 2026. Maintenance dates (Start, Last Modified, Stop) are not
part of the description and are left out. Plain-English lines are this
project's reading of that text, not X12 text.

Sources:
- Claim Adjustment Reason Codes: https://x12.org/codes/claim-adjustment-reason-codes
- Remittance Advice Remark Codes: https://x12.org/codes/remittance-advice-remark-codes
- Group code names are printed on the CARC page. X12 says those codes
  generally assign responsibility for the adjustment amounts.

Only codes listed here are described. Anything else stays unclassified.
The lists are updated by X12 about three times a year, so this snapshot
can go stale.
"""

from __future__ import annotations

from dataclasses import dataclass

CARC_SOURCE_URL = "https://x12.org/codes/claim-adjustment-reason-codes"
RARC_SOURCE_URL = "https://x12.org/codes/remittance-advice-remark-codes"
CODE_LIST_RETRIEVED = "December 2, 2026"


@dataclass(frozen=True)
class CarcEntry:
    code: str
    official: str
    plain: str
    short_label: str


@dataclass(frozen=True)
class RarcEntry:
    code: str
    official: str
    plain: str
    is_alert: bool


# Names as published on the X12 CARC page. The page shows the PI name with
# a space in the code cell ("P I"); the 835 value is PI.
GROUP_NAMES: dict[str, str] = {
    "CO": "Contractual Obligation",
    "CR": "Corrections and Reversal",
    "OA": "Other Adjustment",
    "PI": "Payer Initiated Reductions",
    "PR": "Patient Responsibility",
}

GROUP_GLOSS: dict[str, str] = {
    "CO": "The payer is treating this amount as the provider's obligation.",
    "CR": "X12 says not to use this group on 005010 and later. Review it by hand.",
    "OA": "Some other adjustment. The reason code says what it actually is.",
    "PI": "A reduction the payer initiated. It is not automatically a contract write-off.",
    "PR": "The payer is treating this amount as the patient's balance.",
}

# CLP02 claim status codes from the X12 835. Labels for the codes this app
# expects to see. Unknown codes fall back to whatever the parser returns.
CLAIM_STATUS_LABELS: dict[str, str] = {
    "1": "Processed as Primary",
    "2": "Processed as Secondary",
    "3": "Processed as Tertiary",
    "4": "Denied",
    "19": "Processed as Primary, Forwarded to Additional Payer(s)",
    "20": "Processed as Secondary, Forwarded to Additional Payer(s)",
    "21": "Processed as Tertiary, Forwarded to Additional Payer(s)",
    "22": "Reversal of Previous Payment",
    "23": "Not Our Claim, Forwarded to Additional Payer(s)",
    "25": "Predetermination Pricing Only - No Payment",
}

# CLP06 claim filing indicator codes used in the sample files, plus a few
# neighbors so an uploaded file is not shown as a raw code only.
FILING_INDICATOR_LABELS: dict[str, str] = {
    "12": "Preferred Provider Organization (PPO)",
    "13": "Point of Service (POS)",
    "14": "Exclusive Provider Organization (EPO)",
    "15": "Indemnity Insurance",
    "16": "HMO Medicare Risk",
    "BL": "Blue Cross/Blue Shield",
    "CI": "Commercial Insurance",
    "HM": "Health Maintenance Organization",
    "MB": "Medicare Part B",
    "MC": "Medicaid",
}


def _carc(code: str, official: str, plain: str, short_label: str) -> CarcEntry:
    return CarcEntry(code, official, plain, short_label)


CARC_CODES: dict[str, CarcEntry] = {
    entry.code: entry
    for entry in [
        _carc(
            "1",
            "Deductible Amount",
            "The patient had not met the deductible, so this much of the allowed amount is the patient's.",
            "CARC 1 deductible",
        ),
        _carc(
            "2",
            "Coinsurance Amount",
            "This is the patient's share of an allowed amount, usually a percent after the deductible.",
            "CARC 2 coinsurance",
        ),
        _carc(
            "3",
            "Co-payment Amount",
            "This is the patient's fixed copay.",
            "CARC 3 copay",
        ),
        _carc(
            "4",
            "The procedure code is inconsistent with the modifier used. Usage: Refer to the 835 Healthcare Policy Identification Segment (loop 2110 Service Payment Information REF), if present.",
            "The modifier on the line does not match the procedure, according to the payer.",
            "CARC 4 modifier does not match the procedure",
        ),
        _carc(
            "16",
            "Claim/service lacks information or has submission/billing error(s). Usage: Do not use this code for claims attachment(s)/other documentation. At least one Remark Code must be provided (may be comprised of either the NCPDP Reject Reason Code, or Remittance Advice Remark Code that is not an ALERT.) Refer to the 835 Healthcare Policy Identification Segment (loop 2110 Service Payment Information REF), if present.",
            "The claim is missing something the payer needs, or the billing data is wrong. The remark says what.",
            "CARC 16 missing or invalid information",
        ),
        _carc(
            "18",
            "Exact duplicate claim/service (Use only with Group Code OA except where state workers' compensation regulations requires CO)",
            "The payer already has this claim, or an exact copy of it.",
            "CARC 18 duplicate",
        ),
        _carc(
            "29",
            "The time limit for filing has expired.",
            "The payer says the claim arrived after the filing deadline.",
            "CARC 29 timely filing",
        ),
        _carc(
            "45",
            "Charge exceeds fee schedule/maximum allowable or contracted/legislated fee arrangement. Usage: This adjustment amount cannot equal the total service or claim charge amount; and must not duplicate provider adjustment amounts (payments and contractual reductions) that have resulted from prior payer(s) adjudication. (Use only with Group Codes PR or CO depending upon liability)",
            "The billed charge is higher than the payer's fee schedule or contract rate. The adjustment is the difference, and it is not supposed to be the entire charge.",
            "CARC 45 fee schedule or contract",
        ),
        _carc(
            "50",
            "These are non-covered services because this is not deemed a 'medical necessity' by the payer. Usage: Refer to the 835 Healthcare Policy Identification Segment (loop 2110 Service Payment Information REF), if present.",
            "The payer is saying the service was not medically necessary.",
            "CARC 50 medical necessity",
        ),
        _carc(
            "59",
            "Processed based on multiple or concurrent procedure rules. (For example multiple surgery or diagnostic imaging, concurrent anesthesia.) Usage: Refer to the 835 Healthcare Policy Identification Segment (loop 2110 Service Payment Information REF), if present.",
            "A multiple-procedure rule reduced this line, for example a second procedure paid at a lower rate.",
            "CARC 59 multiple procedure reduction",
        ),
        _carc(
            "96",
            "Non-covered charge(s). At least one Remark Code must be provided (may be comprised of either the NCPDP Reject Reason Code, or Remittance Advice Remark Code that is not an ALERT.) Usage: Refer to the 835 Healthcare Policy Identification Segment (loop 2110 Service Payment Information REF), if present.",
            "The payer is saying this charge is not covered. The remark should say more.",
            "CARC 96 non-covered",
        ),
        _carc(
            "97",
            "The benefit for this service is included in the payment/allowance for another service/procedure that has already been adjudicated. Usage: Refer to the 835 Healthcare Policy Identification Segment (loop 2110 Service Payment Information REF), if present.",
            "The payer already included this service in the payment for another service on the claim.",
            "CARC 97 included in another service",
        ),
        _carc(
            "109",
            "Claim/service not covered by this payer/contractor. You must send the claim/service to the correct payer/contractor.",
            "This payer says the claim belongs to a different plan.",
            "CARC 109 wrong payer",
        ),
        _carc(
            "197",
            "Precertification/authorization/notification/pre-treatment absent.",
            "The payer says no precertification, authorization, or advance notice was on the claim.",
            "CARC 197 authorization absent",
        ),
        _carc(
            "204",
            "This service/equipment/drug is not covered under the patient's current benefit plan",
            "The patient's current plan does not cover this service, equipment, or drug.",
            "CARC 204 not in the benefit plan",
        ),
        _carc(
            "234",
            "This procedure is not paid separately. At least one Remark Code must be provided (may be comprised of either the NCPDP Reject Reason Code, or Remittance Advice Remark Code that is not an ALERT.)",
            "The payer does not pay this procedure on its own.",
            "CARC 234 not paid separately",
        ),
        _carc(
            "252",
            "An attachment/other documentation is required to adjudicate this claim/service. At least one Remark Code must be provided (may be comprised of either the NCPDP Reject Reason Code, or Remittance Advice Remark Code that is not an ALERT).",
            "The payer wants an attachment or other documentation before it will finish the claim.",
            "CARC 252 documentation required",
        ),
        _carc(
            "253",
            "Sequestration - reduction in federal payment",
            "A federal sequestration cut, not a clinical denial.",
            "CARC 253 sequestration",
        ),
    ]
}


def _rarc(code: str, official: str, plain: str) -> RarcEntry:
    return RarcEntry(code, official, plain, official.startswith("Alert:"))


RARC_CODES: dict[str, RarcEntry] = {
    entry.code: entry
    for entry in [
        _rarc(
            "M14",
            "No separate payment for an injection administered during an office visit, and no payment for a full office visit if the patient only received an injection.",
            "The payer is not paying an injection administration separately when it was given during an office visit. It is also saying it will not pay a full visit if the injection was the only service.",
        ),
        _rarc(
            "M15",
            "Separately billed services/tests have been bundled as they are considered components of the same procedure. Separate payment is not allowed.",
            "The payer bundled this service into another procedure and will not pay it on its own.",
        ),
        _rarc(
            "M62",
            "Missing/incomplete/invalid treatment authorization code.",
            "The authorization number is missing, incomplete, or invalid.",
        ),
        _rarc(
            "M76",
            "Missing/incomplete/invalid diagnosis or condition.",
            "The diagnosis is missing, incomplete, or invalid.",
        ),
        _rarc(
            "MA130",
            "Your claim contains incomplete and/or invalid information, and no appeal rights are afforded because the claim is unprocessable. Please submit a new claim with the complete/correct information.",
            "The payer says the claim cannot be processed as submitted, and that an appeal is not the path. Send a corrected claim.",
        ),
        _rarc(
            "N111",
            "No appeal right except duplicate claim/service issue. This service was included in a claim that has been previously billed and adjudicated.",
            "The payer says this was already billed and adjudicated. The only dispute it will consider is whether this is really a duplicate.",
        ),
        _rarc(
            "N211",
            "Alert: You may not appeal this decision.",
            "This is an alert, not a dollar adjustment. The payer is saying you may not appeal. Check the plan's appeal rules before you take that as the last word.",
        ),
        _rarc(
            "N216",
            "We do not offer coverage for this type of service or the patient is not enrolled in this portion of our benefit package.",
            "The plan does not cover this type of service, or the patient is not enrolled in the part of the benefit that would cover it.",
        ),
        _rarc(
            "N381",
            "Alert: Consult our contractual agreement for restrictions/billing/payment information related to these charges.",
            "This is an alert, not a dollar adjustment. The payer is pointing at the contract for how these charges are paid.",
        ),
    ]
}


def carc_entry(code: str) -> CarcEntry | None:
    return CARC_CODES.get(code.upper())


def rarc_entry(code: str) -> RarcEntry | None:
    return RARC_CODES.get(code.upper())
