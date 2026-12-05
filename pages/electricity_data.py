"""Manual electricity consumption entry, editing, and record management page."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from core.calculations import DuplicatePeriodError, MONTH_NAMES
from core.database import (
    add_electricity_record,
    delete_electricity_record,
    update_electricity_record,
)
from core.ui_helpers import render_page_header, require_organization


def render(ctx: dict[str, Any]) -> None:
    render_page_header(
        "Electricity Consumption Data",
        "Log monthly electricity consumption (kWh), prevent duplicate periods, and manage historical entries.",
    )

    if not require_organization(ctx):
        return

    org = ctx["org"]
    org_id = int(org["id"])
    db_path = ctx["db_path"]
    active_factor = ctx["active_factor"]
    df: pd.DataFrame = ctx["records_df"]

    st.caption(
        f"New entries automatically calculate estimated Scope 2 emissions using active factor "
        f"`{active_factor['version_code']}` (`{active_factor['factor_value']:.3f} {active_factor['unit']}`)."
    )

    # Section A: Add New Monthly Record
    with st.expander("Add New Monthly Electricity Record", expanded=df.empty):
        with st.form("manual_entry_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            with c1:
                month_label = st.selectbox(
                    "Month *",
                    options=[MONTH_NAMES[m] for m in range(1, 13)],
                    index=0,
                )
                month_num = [k for k, v in MONTH_NAMES.items() if v == month_label][0]
            with c2:
                year_val = st.number_input(
                    "Year *",
                    min_value=2000,
                    max_value=2100,
                    value=int(org["reporting_year"]),
                    step=1,
                )
            with c3:
                kwh_val = st.number_input(
                    "Electricity Consumed (kWh) *",
                    min_value=0.0,
                    value=0.0,
                    step=50.0,
                    format="%.2f",
                )

            c4, c5 = st.columns([1, 2])
            with c4:
                bill_amt_raw = st.text_input(
                    "Bill Amount in INR (Optional)",
                    value="",
                    placeholder="e.g., 14500.00",
                )
            with c5:
                notes_val = st.text_input(
                    "Notes (Optional)",
                    value="",
                    placeholder="e.g., Summer AC usage or tariff details",
                )

            submitted = st.form_submit_button("Save Electricity Record", type="primary")

        if submitted:
            try:
                bill_amt = float(bill_amt_raw.strip()) if bill_amt_raw.strip() else None
                rec = add_electricity_record(
                    org_id=org_id,
                    month=month_num,
                    year=int(year_val),
                    kwh=float(kwh_val),
                    bill_amount_inr=bill_amt,
                    notes=notes_val,
                    source_type="manual",
                    db_path=db_path,
                )
                st.success(
                    f"Saved {rec['month']:02d}/{rec['year']}: {rec['kwh']:,.1f} kWh "
                    f"→ {rec['co2_emissions_kg']:,.2f} kg CO2e estimated."
                )
                st.rerun()
            except DuplicatePeriodError as exc:
                st.error(f"Duplicate period blocked: {exc}")
            except ValueError as exc:
                st.error(str(exc))

    st.markdown("---")
    st.subheader("Recorded Monthly Electricity Data")

    if df.empty:
        st.info("No electricity consumption records found yet. Add a monthly entry above or upload an electricity bill.")
        return

    display_df = df[
        [
            "id",
            "period_label",
            "kwh",
            "bill_amount_inr",
            "emission_factor_version",
            "emission_factor_value",
            "co2_emissions_kg",
            "source_type",
            "notes",
        ]
    ].copy()
    display_df.columns = [
        "ID",
        "Period",
        "Electricity (kWh)",
        "Bill Amount (INR)",
        "Factor Version",
        "Factor (kg/kWh)",
        "Estimated CO2 (kg)",
        "Source",
        "Notes",
    ]
    st.dataframe(display_df, use_container_width=True, hide_index=True)

    # Section B: Edit or Delete Existing Record
    st.markdown("---")
    st.subheader("Edit or Delete an Existing Record")
    record_options = {
        f"ID {int(r.id)} — {r.period_label} ({float(r.kwh):,.1f} kWh)": int(r.id)
        for r in df.itertuples(index=False)
    }
    selected_label = st.selectbox("Select record to edit or delete", options=list(record_options.keys()))
    selected_id = record_options[selected_label]
    selected_row = df[df["id"] == selected_id].iloc[0]

    with st.form("edit_record_form"):
        ec1, ec2, ec3 = st.columns(3)
        with ec1:
            edit_month_label = st.selectbox(
                "Month",
                options=[MONTH_NAMES[m] for m in range(1, 13)],
                index=int(selected_row["month"]) - 1,
            )
            edit_month = [k for k, v in MONTH_NAMES.items() if v == edit_month_label][0]
        with ec2:
            edit_year = st.number_input(
                "Year",
                min_value=2000,
                max_value=2100,
                value=int(selected_row["year"]),
                step=1,
            )
        with ec3:
            edit_kwh = st.number_input(
                "Electricity Consumed (kWh)",
                min_value=0.0,
                value=float(selected_row["kwh"]),
                step=50.0,
                format="%.2f",
            )

        ec4, ec5 = st.columns([1, 2])
        with ec4:
            cur_bill = (
                f"{float(selected_row['bill_amount_inr']):.2f}"
                if pd.notna(selected_row["bill_amount_inr"])
                else ""
            )
            edit_bill_raw = st.text_input("Bill Amount in INR (Optional)", value=cur_bill)
        with ec5:
            edit_notes = st.text_input("Notes", value=str(selected_row["notes"] or ""))

        recalc_active = st.checkbox(
            f"Recalculate using currently active factor ({active_factor['version_code']}: {active_factor['factor_value']:.3f})",
            value=False,
            help="Leave unchecked to preserve this record's historical emission factor version while recalculating CO2 for the updated kWh.",
        )

        btn_col1, btn_col2 = st.columns(2)
        with btn_col1:
            save_edit = st.form_submit_button("Update & Recalculate CO2", type="primary")
        with btn_col2:
            delete_rec = st.form_submit_button("Delete Record")

    if save_edit:
        try:
            edit_bill = float(edit_bill_raw.strip()) if edit_bill_raw.strip() else None
            updated = update_electricity_record(
                record_id=selected_id,
                org_id=org_id,
                month=edit_month,
                year=int(edit_year),
                kwh=float(edit_kwh),
                bill_amount_inr=edit_bill,
                notes=edit_notes,
                recalculate_with_active=recalc_active,
                db_path=db_path,
            )
            st.success(
                f"Updated {updated['month']:02d}/{updated['year']}: {updated['kwh']:,.1f} kWh "
                f"→ recalculated {updated['co2_emissions_kg']:,.2f} kg CO2e."
            )
            st.rerun()
        except (DuplicatePeriodError, ValueError) as exc:
            st.error(str(exc))

    if delete_rec:
        if delete_electricity_record(record_id=selected_id, org_id=org_id, db_path=db_path):
            st.success("Deleted selected electricity record.")
            st.rerun()
