"""Electricity bill upload, OCR/PDF extraction, and confirmation workflow page."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from core.bill_extractor import extract_bill_data
from core.calculations import DuplicatePeriodError, MONTH_NAMES
from core.database import (
    add_electricity_record,
    list_uploaded_bills,
    save_uploaded_bill,
    update_electricity_record,
)
from core.ui_helpers import render_page_header, require_organization


def render(ctx: dict[str, Any]) -> None:
    render_page_header(
        "Electricity Bill Upload & Extraction",
        "Upload PDF, JPG, or PNG utility bills, inspect extracted fields, and confirm before saving.",
    )

    if not require_organization(ctx):
        return

    org = ctx["org"]
    org_id = int(org["id"])
    db_path = ctx["db_path"]
    records_df: pd.DataFrame = ctx["records_df"]

    uploaded = st.file_uploader(
        "Upload Electricity Bill (PDF, JPG, JPEG, PNG)",
        type=["pdf", "jpg", "jpeg", "png"],
        accept_multiple_files=False,
        help="Extracted fields are always shown in an editable review form before anything is saved.",
    )

    if uploaded is not None:
        file_bytes = uploaded.getvalue()
        file_sig = f"{uploaded.name}:{len(file_bytes)}"

        if st.session_state.get("bill_last_sig") != file_sig:
            try:
                result = extract_bill_data(uploaded.name, file_bytes)
                bill_meta = save_uploaded_bill(
                    org_id=org_id,
                    filename=result.filename,
                    file_type=result.file_type,
                    file_size_bytes=result.file_size_bytes,
                    extraction_method=result.extraction_method,
                    extraction_status=result.extraction_status,
                    raw_text=result.raw_text,
                    extracted_month=result.extracted_month,
                    extracted_year=result.extracted_year,
                    extracted_kwh=result.extracted_kwh,
                    extracted_amount_inr=result.extracted_amount_inr,
                    consumer_number=result.consumer_number,
                    utility_provider=result.utility_provider,
                    confidence_note=result.confidence_note,
                    db_path=db_path,
                )
                st.session_state["bill_last_sig"] = file_sig
                st.session_state["bill_extraction"] = result
                st.session_state["bill_meta_id"] = int(bill_meta["id"])
            except ValueError as exc:
                st.session_state.pop("bill_extraction", None)
                st.session_state.pop("bill_meta_id", None)
                st.error(f"Could not process uploaded file: {exc}")
                return

        result = st.session_state.get("bill_extraction")
        bill_meta_id = st.session_state.get("bill_meta_id")

        if result is not None:
            if result.extraction_status == "extracted":
                st.success(result.confidence_note)
            elif result.extraction_status == "partial":
                st.warning(result.confidence_note)
            else:
                st.warning(result.confidence_note)

            for warn in result.warnings:
                st.caption(f"Notice: {warn}")

            with st.expander("View Extracted Raw Text Preview", expanded=False):
                if result.raw_text.strip():
                    st.text(result.raw_text[:4000])
                else:
                    st.caption("No machine-readable text extracted from this file.")

            st.subheader("Confirm & Edit Extracted Bill Details Before Saving")
            default_month = result.extracted_month or 1
            default_year = result.extracted_year or int(org["reporting_year"])
            default_kwh = float(result.extracted_kwh) if result.extracted_kwh is not None else 0.0
            default_amount = (
                f"{result.extracted_amount_inr:.2f}"
                if result.extracted_amount_inr is not None
                else ""
            )
            note_parts = []
            if result.utility_provider:
                note_parts.append(f"Utility: {result.utility_provider}")
            if result.consumer_number:
                note_parts.append(f"Consumer No: {result.consumer_number}")
            note_parts.append(f"Bill file: {result.filename}")

            with st.form("confirm_bill_form"):
                c1, c2, c3 = st.columns(3)
                with c1:
                    conf_month_name = st.selectbox(
                        "Billing Month *",
                        options=[MONTH_NAMES[m] for m in range(1, 13)],
                        index=max(0, min(11, default_month - 1)),
                    )
                    conf_month = [k for k, v in MONTH_NAMES.items() if v == conf_month_name][0]
                with c2:
                    conf_year = st.number_input(
                        "Billing Year *",
                        min_value=2000,
                        max_value=2100,
                        value=int(default_year),
                        step=1,
                    )
                with c3:
                    conf_kwh = st.number_input(
                        "Electricity Consumed (kWh) *",
                        min_value=0.0,
                        value=default_kwh,
                        step=10.0,
                        format="%.2f",
                    )

                c4, c5, c6 = st.columns(3)
                with c4:
                    conf_amount_raw = st.text_input(
                        "Bill Amount in INR (Optional)",
                        value=default_amount,
                    )
                with c5:
                    conf_utility = st.text_input(
                        "Utility Provider (Optional)",
                        value=result.utility_provider,
                    )
                with c6:
                    conf_consumer = st.text_input(
                        "Consumer / Account No. (Optional)",
                        value=result.consumer_number,
                    )

                conf_notes = st.text_input("Notes", value=" | ".join(note_parts))
                overwrite_existing = st.checkbox(
                    "If a record already exists for this month/year, update it instead of rejecting",
                    value=False,
                )
                save_bill_btn = st.form_submit_button("Confirm & Save to Database", type="primary")

            if save_bill_btn:
                try:
                    conf_amount = float(conf_amount_raw.strip()) if conf_amount_raw.strip() else None
                    final_notes = conf_notes.strip()
                    if conf_utility.strip() and conf_utility.strip() not in final_notes:
                        final_notes = f"Utility: {conf_utility.strip()} | {final_notes}".strip(" |")
                    if conf_consumer.strip() and conf_consumer.strip() not in final_notes:
                        final_notes = f"Consumer: {conf_consumer.strip()} | {final_notes}".strip(" |")

                    try:
                        saved_rec = add_electricity_record(
                            org_id=org_id,
                            month=conf_month,
                            year=int(conf_year),
                            kwh=float(conf_kwh),
                            bill_amount_inr=conf_amount,
                            notes=final_notes,
                            source_type="bill_upload",
                            bill_id=bill_meta_id,
                            db_path=db_path,
                        )
                        st.success(
                            f"Confirmed and saved {saved_rec['month']:02d}/{saved_rec['year']}: "
                            f"{saved_rec['kwh']:,.1f} kWh → {saved_rec['co2_emissions_kg']:,.2f} kg CO2e."
                        )
                        st.rerun()
                    except DuplicatePeriodError as dup_exc:
                        if overwrite_existing and not records_df.empty:
                            match = records_df[
                                (records_df["year"] == int(conf_year))
                                & (records_df["month"] == int(conf_month))
                            ]
                            if not match.empty:
                                existing_id = int(match.iloc[0]["id"])
                                updated = update_electricity_record(
                                    record_id=existing_id,
                                    org_id=org_id,
                                    month=conf_month,
                                    year=int(conf_year),
                                    kwh=float(conf_kwh),
                                    bill_amount_inr=conf_amount,
                                    notes=final_notes,
                                    recalculate_with_active=True,
                                    db_path=db_path,
                                )
                                st.success(
                                    f"Updated existing record {updated['month']:02d}/{updated['year']}: "
                                    f"{updated['kwh']:,.1f} kWh → {updated['co2_emissions_kg']:,.2f} kg CO2e."
                                )
                                st.rerun()
                        st.error(f"Duplicate period protection: {dup_exc}")
                except ValueError as exc:
                    st.error(str(exc))

    st.markdown("---")
    st.subheader("Uploaded Bill Processing History")
    bills = list_uploaded_bills(org_id=org_id, db_path=db_path)
    if bills:
        bills_df = pd.DataFrame(bills)[
            [
                "id",
                "filename",
                "file_type",
                "extraction_method",
                "extraction_status",
                "extracted_kwh",
                "extracted_amount_inr",
                "utility_provider",
                "created_at",
            ]
        ]
        bills_df.columns = [
            "Bill ID",
            "Filename",
            "Type",
            "Method",
            "Status",
            "Extracted kWh",
            "Extracted INR",
            "Utility",
            "Uploaded At (UTC)",
        ]
        st.dataframe(bills_df, use_container_width=True, hide_index=True)
    else:
        st.info("No bills uploaded yet for this organization.")
