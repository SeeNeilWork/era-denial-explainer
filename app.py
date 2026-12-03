"""Streamlit app: plain-English reading of an 835 remittance.

Run from the repository root:

    streamlit run app.py
"""

from __future__ import annotations

from decimal import Decimal

import pandas as pd
import streamlit as st

from era_explainer.catalog import CATALOG, load_all_samples, load_sample
from era_explainer.classify import classify_remittance
from era_explainer.codes import (
    CARC_SOURCE_URL,
    CODE_LIST_RETRIEVED,
    GROUP_GLOSS,
    GROUP_NAMES,
    RARC_SOURCE_URL,
)
from era_explainer.fee_schedule import (
    FAKE_FEE_SCHEDULE_NOTE,
    PROCEDURE_LABEL_NOTE,
    PROCEDURES,
)
from era_explainer.models import Adjustment, Claim, Remittance, ServiceLine
from era_explainer.money import format_money
from era_explainer.parse_remit import RemitParseError, parse_text
from era_explainer.summarize import MoneySummary, summarize

BANNER = (
    "Portfolio demo on synthetic data. Not a production billing system, and "
    "not a system from any employer. Do not upload real patient information."
)


def main() -> None:
    st.set_page_config(
        page_title="ERA Denial Explainer",
        layout="wide",
    )
    _style()
    st.title("ERA denial explainer")
    st.write(
        "An 835 is the electronic remittance a payer sends after it adjudicates "
        "a claim. It says what was billed, what was allowed, what was paid, and "
        "why the rest was adjusted. This app reads that file and turns the group "
        "code, the reason code, and the remark into a next step."
    )
    st.info(BANNER)

    specs = {spec.title: spec for spec in CATALOG}
    choice = st.sidebar.selectbox(
        "Sample file",
        ["All sample files", *[spec.title for spec in CATALOG]],
    )
    upload = st.sidebar.file_uploader(
        "Or upload an 835",
        type=["835", "txt", "edi", "dat"],
        help="Synthetic or de-identified files only. Do not upload real patient information.",
    )
    st.sidebar.divider()
    st.sidebar.markdown("**Fake fee schedule**")
    st.sidebar.caption(FAKE_FEE_SCHEDULE_NOTE)
    st.sidebar.caption(PROCEDURE_LABEL_NOTE)
    st.sidebar.dataframe(
        pd.DataFrame(
            [
                {"Code": item.code, "Allowed": format_money(item.expected_allowed)}
                for item in PROCEDURES.values()
            ]
        ),
        hide_index=True,
        width="stretch",
    )
    with st.sidebar.expander("How to read a line"):
        st.write(
            "Each adjustment has a group code and a CARC. The group says who the "
            "payer assigned the dollars to. CO is the provider's contractual "
            "obligation. PR is the patient's balance. OA is some other adjustment. "
            "PI is a reduction the payer initiated. The CARC says why. A RARC is a "
            "remark. It adds detail and does not carry dollars of its own."
        )

    remittances, heading, blurb = _selection(choice, specs, upload)
    if remittances is None:
        return

    st.subheader(heading)
    if blurb:
        st.caption(blurb)

    summary = summarize(remittances)
    _render_summary(summary)
    _render_worklist(summary)

    st.subheader("Claims")
    expanded = len(remittances) == 1
    for remit in remittances:
        _render_remittance(remit, expanded=expanded)

    with st.expander("About this demo"):
        st.write(
            "This is a personal portfolio project. The sample files are synthetic. "
            "Payer names, the clinic, NPIs, member IDs, patient names, check numbers, "
            "and the fee schedule are fake. Nothing here is from an employer, and "
            "none of it is a real remittance."
        )
        st.write(
            "Suggested actions are rules of thumb from the group code and the CARC. "
            "They are not an appeal decision, not billing advice, and not a contract "
            "comparison. Codes that are not in the small local list are labeled "
            "unclassified instead of guessed."
        )
        st.write(
            f"CARC descriptions were copied from the X12 list on {CODE_LIST_RETRIEVED}: {CARC_SOURCE_URL}. "
            f"RARC descriptions were copied from the X12 list on the same date: {RARC_SOURCE_URL}."
        )
        st.write(
            "Parsing uses edi-835-parser 1.8.0 by Keiron Stoddart, published by "
            "Senscio Systems, MIT license. That version keeps only the first reason "
            "code on a service line and skips claim-level adjustments, so this app "
            "reads the rest of the CAS segment itself."
        )


def _selection(choice, specs, upload):
    if upload is not None:
        try:
            text = _decode_upload(upload.getvalue())
            remit = classify_remittance(parse_text(text, source_name=upload.name))
        except RemitParseError as exc:
            st.error(f"{upload.name} could not be read as an 835. {exc}")
            return None, "", ""
        except Exception as exc:  # noqa: BLE001 - show any other failure plainly
            st.error(
                f"Something went wrong while reading {upload.name} "
                f"({type(exc).__name__}: {exc}). The file may use an 835 layout "
                "this app does not handle. Try a sample file, or check the "
                "upload is a single 835 transaction set."
            )
            return None, "", ""
        return (
            [remit],
            f"Uploaded file: {upload.name}",
            "Clear the upload in the sidebar to return to the sample files.",
        )
    if choice == "All sample files":
        return (
            load_all_samples(),
            "All sample files",
            "Ten synthetic remittances for one fake clinic, FAKE NORTH CLINIC. "
            "Patients, payers, and NPIs are made up.",
        )
    spec = specs[choice]
    return [load_sample(spec)], spec.title, spec.scenario


def _decode_upload(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _render_summary(summary: MoneySummary) -> None:
    st.subheader("Summary")
    top = st.columns(4)
    top[0].metric("Billed", format_money(summary.billed))
    top[1].metric("Paid", format_money(summary.paid))
    top[2].metric(
        "Money at risk",
        format_money(summary.money_at_risk),
        help=(
            "Denial adjustments the payer did not assign to the patient, plus any "
            "shortfall versus the fake fee schedule. The shortfall is not new money "
            "on top of the billed charge."
        ),
    )
    top[3].metric(
        "Patient balance",
        format_money(summary.patient_balance),
        help="PR adjustments, including deductible, coinsurance, copay, and non-covered amounts the payer assigned to the patient. Not included in money at risk.",
    )
    second = st.columns(3)
    second[0].metric("Contractual write-off", format_money(summary.contractual))
    second[1].metric("Denial balance", format_money(summary.denial_at_risk))
    second[2].metric(
        "Underpayment vs fake schedule",
        format_money(summary.underpayment_at_risk),
    )
    if summary.unclassified != Decimal("0.00"):
        st.caption(
            f"Unclassified adjustments, not included in money at risk: {format_money(summary.unclassified)}."
        )
    st.caption(
        "Billed should equal paid plus contractual write-off plus patient balance "
        "plus denial balance, when every adjustment falls into one of those buckets. "
        "The underpayment shortfall is a slice of dollars the payer already paid or "
        "already called contractual. It is not added again."
    )

    left, right = st.columns(2)
    with left:
        st.markdown("**Money at risk by reason**")
        if summary.at_risk_by_reason:
            st.dataframe(
                pd.DataFrame(
                    [
                        {"Reason": row.reason, "Dollars": format_money(row.amount), "Items": row.count}
                        for row in summary.at_risk_by_reason
                    ]
                ),
                hide_index=True,
                width="stretch",
            )
        else:
            st.write("No payer money at risk on this file.")
    with right:
        st.markdown("**Money at risk by payer**")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Payer": row.payer,
                        "Billed": format_money(row.billed),
                        "Paid": format_money(row.paid),
                        "Money at risk": format_money(row.money_at_risk),
                        "Patient": format_money(row.patient_balance),
                    }
                    for row in summary.at_risk_by_payer
                ]
            ),
            hide_index=True,
            width="stretch",
        )

    if summary.patient_by_reason:
        st.markdown("**Patient balance by reason**")
        st.caption("Kept separate from money at risk. These dollars were assigned to the patient.")
        st.dataframe(
            pd.DataFrame(
                [
                    {"Reason": row.reason, "Dollars": format_money(row.amount), "Items": row.count}
                    for row in summary.patient_by_reason
                ]
            ),
            hide_index=True,
            width="stretch",
        )


def _render_worklist(summary: MoneySummary) -> None:
    st.subheader("Worklist")
    st.caption("Actionable rows, largest dollars first. Contractual write-offs are not listed.")
    if not summary.worklist:
        st.write("Nothing to work. No denial, patient balance, or underpayment.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Dollars": format_money(item.amount),
                    "Suggested action": item.action,
                    "Reason": item.reason_label,
                    "Payer": item.payer,
                    "Claim": item.claim_id,
                    "Patient": item.patient,
                    "Line": item.procedure,
                }
                for item in summary.worklist
            ]
        ),
        hide_index=True,
        width="stretch",
    )


def _render_remittance(remit: Remittance, expanded: bool) -> None:
    one = summarize([remit])
    patients = ", ".join(claim.patient_name for claim in remit.claims)
    claims = ", ".join(claim.patient_control_number for claim in remit.claims)
    label = (
        f"{remit.payer} · {claims} · {patients} · "
        f"paid {format_money(remit.paid)} · at risk {format_money(one.money_at_risk)}"
    )
    with st.expander(label, expanded=expanded):
        if remit.warnings:
            for warning in remit.warnings:
                st.warning(warning)
        place = ", ".join(
            part
            for part in [
                remit.payer_city.title() if remit.payer_city else None,
                remit.payer_state,
                remit.payer_zip,
            ]
            if part
        )
        pay_date = remit.payment_date.isoformat() if remit.payment_date else "unknown date"
        st.write(
            f"**{remit.payer}** (id {remit.payer_id or 'none'}) paid "
            f"**{format_money(remit.payment_amount)}** on {pay_date} "
            f"by {remit.payment_method or 'an unstated method'}."
        )
        st.caption(
            f"Payee {remit.payee}, NPI {remit.payee_id or 'none'}. "
            f"Trace {remit.trace_number or 'none'}. "
            f"Payer address {remit.payer_address or 'none'}, {place or 'no city'}. "
            f"File {remit.source_name}."
        )
        for claim in remit.claims:
            _render_claim(claim)


def _render_claim(claim: Claim) -> None:
    filing = claim.filing_indicator or ""
    if claim.filing_indicator_label:
        filing = f"{filing} ({claim.filing_indicator_label})"
    service_date = claim.statement_date.isoformat() if claim.statement_date else "unknown"
    st.markdown(f"#### {claim.patient_control_number} · {claim.patient_name}")
    st.write(
        f"Status {claim.status_code} ({claim.status_label}). "
        f"Patient id {claim.patient_id or 'none'}. "
        f"Payer claim number {claim.icn or 'none'}. "
        f"Filing indicator {filing or 'none'}. "
        f"Statement date {service_date}."
    )
    if claim.rendering_provider:
        st.caption(
            f"Rendering provider {claim.rendering_provider}, NPI {claim.rendering_npi or 'none'}. Fake."
        )
    metrics = st.columns(4)
    metrics[0].metric("Claim billed", format_money(claim.billed))
    metrics[1].metric("Claim paid", format_money(claim.paid))
    metrics[2].metric("Patient responsibility", format_money(claim.patient_responsibility))
    metrics[3].metric(
        "Balance check",
        "Ties" if claim.balance_delta == Decimal("0.00") else format_money(claim.balance_delta),
        help="Billed minus paid minus every adjustment on the claim and its lines. Ties means zero.",
    )
    if claim.patient_responsibility_reported is not None:
        st.caption(
            f"CLP patient-responsibility field: {format_money(claim.patient_responsibility_reported)}. "
            f"PR adjustments add up to {format_money(claim.patient_responsibility)}."
        )
    if claim.adjustments:
        st.markdown("**Claim-level adjustments**")
        st.caption("These were not on a service line, so they are not spread across the lines.")
        _render_adjustments(claim.adjustments)
    for line in claim.service_lines:
        _render_line(line)


def _render_line(line: ServiceLine) -> None:
    label = line.procedure_label or "No short label stored"
    modifier = f" modifier {line.modifier}" if line.modifier else ""
    when = line.service_date.isoformat() if line.service_date else "no service date"
    units = line.units if line.units is not None else "?"
    with st.container(border=True):
        st.markdown(f"**{line.procedure}** — {label}{modifier}")
        st.caption(f"{when} · {units} unit(s). {PROCEDURE_LABEL_NOTE}")
        cols = st.columns(4)
        cols[0].metric("Billed", format_money(line.billed))
        cols[1].metric("Allowed", format_money(line.allowed or Decimal("0.00")))
        cols[2].metric("Paid", format_money(line.paid))
        cols[3].metric("Patient responsibility", format_money(line.patient_responsibility))
        st.caption(line.allowed_basis)
        if line.adjustments:
            _render_adjustments(line.adjustments)
        else:
            st.caption("No adjustments on this line.")
        if line.remarks:
            st.markdown("**Remarks**")
            st.caption("A remark sits on the line. The 835 does not tie it to one adjustment.")
            for remark in line.remarks:
                _render_remark(remark)
        if line.underpayment is not None:
            finding = line.underpayment
            st.info(
                f"**{finding.classification.title()}.** Suggested action: {finding.action}. "
                f"{finding.explanation}"
            )


def _render_adjustments(adjustments: list[Adjustment]) -> None:
    order = ["CO", "PR", "OA", "PI", "CR"]
    grouped: dict[str, list[Adjustment]] = {}
    for item in adjustments:
        grouped.setdefault(item.group, []).append(item)
    for group in order + [key for key in grouped if key not in order]:
        items = grouped.get(group)
        if not items:
            continue
        name = GROUP_NAMES.get(group, "Unrecognized group")
        st.markdown(f"**{group} — {name}**")
        gloss = GROUP_GLOSS.get(group)
        if gloss:
            st.caption(gloss)
        for item in items:
            st.markdown(
                f"CARC {item.carc} · {format_money(item.amount)} · "
                f"{item.classification} · suggested action: **{item.action}**"
            )
            if item.official:
                st.caption(f"X12 description: {item.official}")
            else:
                st.caption("No X12 description is stored for this code in this app.")
            st.write(item.explanation)


def _render_remark(remark) -> None:
    kind = "Alert" if remark.is_alert else "Remark"
    if remark.official:
        st.markdown(f"{kind} {remark.code}")
        st.caption(f"X12 description: {remark.official}")
        st.write(remark.plain)
    else:
        st.markdown(f"Remark {remark.code}")
        st.caption(
            "This remark code is not in the small list this app describes "
            f"(X12 list retrieved {CODE_LIST_RETRIEVED})."
        )


def _style() -> None:
    st.markdown(
        """
        <style>
        .block-container { padding-top: 1.4rem; max-width: 1200px; }
        div[data-testid="stMetric"] {
            background: #f4f7fb;
            border: 1px solid #e2e8f0;
            border-radius: 8px;
            padding: 0.55rem 0.75rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
