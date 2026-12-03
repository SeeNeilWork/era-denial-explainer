# ERA denial explainer

An 835 is the file a health plan sends after it adjudicates a claim. It says what was billed, what the plan allowed, what it paid, and why the rest was adjusted. The adjustment is a group code plus a reason code, sometimes with a remark. Billing teams turn that into a next step: write it off, bill the patient, correct the claim, appeal, or look at it before doing any of those.

This app reads an 835 and says that next step in plain English. It also adds up the dollars that still need a decision.

This is a personal portfolio project. The files in `samples/` are synthetic. The payer names, the clinic, the NPIs, the member IDs, the patient names, and the fee schedule are made up. It is not a production billing system, it is not medical or billing advice, and it is not a system from any employer. Do not put real patient information in it.

## What you can do with it

- Open one of the sample files, or upload an 835.
- For each claim and each service line, see billed, allowed, paid, and patient responsibility.
- See the adjustments grouped by group code (CO, PR, OA, PI) and CARC, with the RARC remarks on the line.
- Read a plain-English line for each code this app actually has a checked description for.
- See a suggested next action: appeal, correct and rebill, bill the patient, write off, or review, with the reason.
- See money at risk by reason and by payer, and a worklist sorted by dollars.

Allowed amount is the payer's `AMT*B6` when the line has one. If it does not, allowed is paid plus deductible, coinsurance, and copay (CARC 1, 2, and 3). A non-covered amount the payer assigned to the patient is not treated as allowed.

## Screenshots

Ten synthetic remittances, one fake clinic. Money at risk is the denial balance plus the shortfall versus the fake fee schedule. Patient balance is kept separate.

![Summary of the ten sample remittances: billed $1,650, paid $466, money at risk $755, patient balance $99](docs/all-samples-summary.png)

The partial denial. The office visit is paid. The injection administration is not, because the payer bundled it into the visit.

![Bundled injection denial: CARC 97 for $45 on procedure 96372, suggested action review, remark M14](docs/bundling-denial.png)

An underpayment check that does not pretend the fake schedule is a contract. The $120 contractual write-off stays a write-off. The $40 gap versus the fake rate is a separate review.

![Underpayment on a level-4 visit: CO-45 of $120 written off, and a $40 shortfall versus the fake fee schedule flagged for review](docs/underpayment.png)

## One denial, walked through

File `samples/10_partial_bundling.835`. Payer FAKE RIVER HEALTH PLAN. Patient Emerson Sample. Claim `FAKE-CLM-1010`. Payment date 2026-03-10. Trace number `FAKECHECK1010`. Claim status 1, processed as primary, because the visit was paid.

The visit, 99213, on 2026-02-25:

| | |
| --- | ---: |
| Billed | $180.00 |
| CO-45, contractual reduction | $85.00 |
| Allowed | $95.00 |
| Paid | $95.00 |

CARC 45 means the charge is above the fee schedule or the contract. Group CO means the payer assigned that difference to the clinic, not the patient. The allowed $95 matches the fake schedule, so there is nothing to appeal. Suggested action: write off $85.

The injection administration, 96372, same day:

| | |
| --- | ---: |
| Billed | $45.00 |
| CO-97, likely denial | $45.00 |
| Allowed | $0.00 |
| Paid | $0.00 |

CARC 97 means the benefit for this service is included in the payment for another service the payer already priced. Remark M14, from the X12 remark list, says there is no separate payment for an injection given during an office visit. Suggested action: review. If the coding and the plan allow a separate payment, appeal with the note. If the bundle is correct, write off the $45. Do not bill the patient for a CO adjustment.

That $45 is the only money at risk on the file. The claim balances: $225 billed = $95 paid + $85 contractual + $45 denial.

## What "money at risk" means here

Across the ten samples:

| Bucket | Amount | What it is |
| --- | ---: | --- |
| Billed | $1,650.00 | Sum of claim charges |
| Paid | $466.00 | What the payers paid |
| Contractual write-off | $370.00 | CO-45 (and the same kind of reduction). Not at risk. |
| Patient balance | $99.00 | Deductible, coinsurance, and a non-covered charge assigned to the patient |
| Denial balance | $715.00 | Denials the payer did not assign to the patient |
| Underpayment vs the fake schedule | $40.00 | Allowed below the fake rate, on a line that was not denied |
| Money at risk | $755.00 | Denial balance plus that $40 |

Paid + contractual write-off + patient balance + denial balance = billed. The $40 underpayment is not added again. On Skyler Sample's 99214, the payer allowed $100 and called $120 a contractual write-off. The fake schedule says $140. The worklist asks for a review of $40, and it still says to write off the $120 the payer reported as CO-45. The schedule is synthetic. A lower allowed amount is not automatically money the payer owes.

The duplicate (CARC 18, $150, group OA) is inside the denial balance because this claim was paid $0. The explanation says to confirm the original claim. If that one was paid, this is not new money.

## Sample files

All ten use payer id, NPI, and member id values that are obviously not real, and the ISA usage indicator is `T` (test). The clinic on every file is FAKE NORTH CLINIC.

| File | What it shows |
| --- | --- |
| `01_clean_payment.835` | Paid in full. Empty worklist. |
| `02_contractual_adjustment.835` | CO-45 down to the fake schedule. Write off. |
| `03_deductible_coinsurance.835` | Deductible and coinsurance in one CAS segment. Bill the patient. |
| `04_timely_filing.835` | CARC 29. Service date is more than a year before the payment. |
| `05_missing_information.835` | CARC 16, missing diagnosis, remark MA130. Correct and rebill. |
| `06_authorization_denial.835` | CARC 197 and a missing authorization number. |
| `07_duplicate.835` | CARC 18 with group OA, which is the group X12 specifies. |
| `08_noncovered_service.835` | CARC 96 with group PR. The patient balance, not the denial balance. |
| `09_underpayment.835` | CO-45 larger than the fake schedule. Write-off and shortfall are separate. |
| `10_partial_bundling.835` | Visit paid, injection bundled. The walkthrough above. |

## Architecture

`app.py` is the Streamlit UI. The library code is in `era_explainer/`.

1. `parse_remit.py` reads the file. Claim, service, payer, payment, remark, and `AMT*B6` structure comes from [edi-835-parser](https://github.com/keiron-stoddart/edi-835-parser) 1.8.0. A small reader in the same module collects every CAS reason and amount, including claim-level CAS and later reason codes in one segment.
2. `codes.py` holds the CARC and RARC text this app will say out loud.
3. `classify.py` assigns a class and a next action. Underpayment is a comparison to `fee_schedule.py`, and a denied line is not also called an underpayment.
4. `summarize.py` adds the dollars and builds the worklist. Write-offs are left off the worklist.

The deductible sample puts CARC 1 and CARC 2 in one `CAS*PR` segment on purpose. edi-835-parser 1.8.0 keeps only the first reason code. A test parses that file with the library and shows the coinsurance is missing, then parses it with this app and shows both amounts. That is why the extra reader exists. The library is still the right base: it installs on Python 3.12, the license is MIT, and it already walks the claims and lines those adjustments belong to.

Code descriptions are not taken from the library's dictionary. That dictionary does not cover codes these samples use, including CARC 197.

## Code lists

CARC text was copied from the X12 Claim Adjustment Reason Code list on December 2, 2026: <https://x12.org/codes/claim-adjustment-reason-codes>.

RARC text was copied from the X12 Remittance Advice Remark Code list on the same date: <https://x12.org/codes/remittance-advice-remark-codes>.

Group code names (CO, CR, OA, PI, PR) are the names on the CARC page. X12 says those codes generally assign responsibility for the adjustment amounts. X12 updates both lists about three times a year, so this snapshot can go stale.

Only the codes in `era_explainer/codes.py` have a description. Anything else is labeled unclassified and sent to review. The app does not guess. The plain-English sentences are this project's reading of the X12 text. They are labeled separately from the X12 description.

Procedure names in the fee schedule are short labels for the demo. They are not AMA CPT descriptors. The rates are not a contract, not a Medicare fee schedule, and not usual-and-customary charges.

## Run it

Python 3.9 or newer. The parser requires that. CI and local testing here used 3.12.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
streamlit run app.py
```

`requirements.txt` lists the same runtime dependencies, without the editable install. Tests:

```bash
pytest
```

GitHub Actions installs the package with `pip install -e ".[dev]"` and runs that same `pytest` on Python 3.12 (`.github/workflows/test.yml`).

## What this does not do

- It does not price a claim against a real contract. The underpayment flag is a demo of the comparison, using a fake schedule.
- It does not decide an appeal. The action is a rule of thumb from the group code and the CARC. A real next step depends on the contract, the authorization file, and timely-filing proof, which are not in the 835.
- It describes a small code list, not the full X12 lists.
- It reads one transaction set per file. A file with a second `ST` is rejected with a message asking for one transaction set per upload; it is not split or merged.
- It does not read provider-level adjustments (`PLB`), interest, or every 835 segment. Claim-level CAS is shown on the claim and is not spread across the service lines.
- Negative adjustment amounts are classified from the code and marked as likely reversals. That path is not what the sample files are for.
- It is not a HIPAA-covered workflow. Do not upload real remittances.

## License

MIT. See [LICENSE](LICENSE).

Parsing depends on edi-835-parser by Keiron Stoddart, published by Senscio Systems, also MIT: <https://github.com/keiron-stoddart/edi-835-parser>.
