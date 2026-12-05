"""Emission factor configuration, demonstration data controls, and workspace settings."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from core.database import (
    add_emission_factor,
    clear_demo_data,
    clear_live_organization_data,
    list_emission_factors,
    recalculate_org_records_with_factor,
    set_active_emission_factor,
)
from core.emission_factors import SUPPORTED_FACTOR_UNITS
from core.sample_data import load_demonstration_dataset
from core.ui_helpers import render_page_header


def render(ctx: dict[str, Any]) -> None:
    render_page_header(
        "Settings & Emission Factor Configuration",
        "Configure authoritative Indian CEA grid emission factors, preserve historical versions, and manage demo data.",
    )

    db_path = ctx["db_path"]
    org = ctx["org"]
    active_factor = ctx["active_factor"]
    factors = list_emission_factors(db_path)

    # 1. Emission Factor Management
    st.subheader("1. Indian Electricity Grid Emission Factors")
    st.caption(
        "Each monthly record stores the exact emission factor version and numeric value used when calculated. "
        "Switching the active factor applies to future records unless you explicitly choose to recalculate existing records."
    )

    factors_df = pd.DataFrame(factors)[
        ["id", "version_code", "factor_value", "unit", "reporting_year", "source_name", "is_active"]
    ].copy()
    factors_df["is_active"] = factors_df["is_active"].map({1: "ACTIVE", 0: ""})
    factors_df.columns = ["ID", "Version Code", "Value", "Unit", "Reporting Year", "Authoritative Source", "Status"]
    st.dataframe(factors_df, use_container_width=True, hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Switch Active Grid Emission Factor**")
        factor_map = {
            f"{f['version_code']} — {f['factor_value']:.3f} {f['unit']} ({f['reporting_year']})": int(f["id"])
            for f in factors
        }
        active_index = 0
        for idx, f in enumerate(factors):
            if int(f["id"]) == int(active_factor["id"]):
                active_index = idx
                break
        selected_label = st.selectbox("Select factor version", options=list(factor_map.keys()), index=active_index)
        selected_factor_id = factor_map[selected_label]

        if st.button("Set as Active Factor for New Records", type="primary"):
            updated = set_active_emission_factor(selected_factor_id, db_path=db_path)
            st.success(f"Activated **{updated['version_code']}** ({updated['factor_value']:.3f} {updated['unit']}).")
            st.rerun()

    with c2:
        st.markdown("**Recalculate Existing Records (Optional)**")
        if org is None:
            st.caption("Register or select an organization to recalculate stored records.")
        else:
            st.caption(
                f"Recompute all stored records for **{org['name']}** using the currently selected factor above."
            )
            confirm_recalc = st.checkbox("Confirm updating historical factor versions on existing records")
            if st.button("Recalculate Stored Records Now", disabled=not confirm_recalc):
                count = recalculate_org_records_with_factor(
                    org_id=int(org["id"]),
                    factor_id=selected_factor_id,
                    db_path=db_path,
                )
                st.success(f"Recalculated {count} electricity record(s) with selected emission factor.")
                st.rerun()

    with st.expander("Add a New / Updated Emission Factor Version", expanded=False):
        with st.form("add_factor_form", clear_on_submit=True):
            fc1, fc2 = st.columns(2)
            with fc1:
                new_ver = st.text_input("Version Code *", placeholder="e.g., CEA-v23.0-FY2026-27")
                new_year = st.text_input("Reporting Year *", placeholder="e.g., FY 2026-27")
                new_val = st.number_input(
                    "Factor Value (kg CO2e/kWh) *",
                    min_value=0.001,
                    max_value=2.500,
                    value=0.675,
                    step=0.005,
                    format="%.4f",
                )
            with fc2:
                new_unit = st.selectbox("Unit", options=list(SUPPORTED_FACTOR_UNITS), index=0)
                new_src = st.text_input(
                    "Authoritative Source *",
                    placeholder="e.g., Central Electricity Authority (CEA), Govt. of India",
                )
                new_notes = st.text_input("Notes (Optional)", placeholder="Methodology or publication reference")
            make_active = st.checkbox("Activate this factor immediately", value=False)
            add_btn = st.form_submit_button("Add Emission Factor Version", type="primary")

        if add_btn:
            try:
                created = add_emission_factor(
                    version_code=new_ver,
                    source_name=new_src,
                    reporting_year=new_year,
                    factor_value=float(new_val),
                    unit=new_unit,
                    notes=new_notes,
                    make_active=make_active,
                    db_path=db_path,
                )
                st.success(f"Added emission factor **{created['version_code']}**.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    st.markdown("---")
    # 2. Demonstration & Live Data Controls
    st.subheader("2. Demonstration Data & Workspace Isolation")
    st.info(
        "Demonstration Data is stored under an isolated sample organization (`is_demo = 1`) and is "
        "never mixed with your Live Organization records (`is_demo = 0`)."
    )

    d1, d2, d3 = st.columns(3)
    with d1:
        if st.button("Load / Reset Demonstration Data", use_container_width=True):
            load_demonstration_dataset(reset_existing=True, db_path=db_path)
            st.session_state["demo_mode"] = True
            st.success("Loaded fresh 15-month Demonstration Dataset and switched to Demonstration Mode.")
            st.rerun()
    with d2:
        if st.button("Delete Demonstration Data", use_container_width=True):
            clear_demo_data(db_path=db_path)
            st.session_state["demo_mode"] = False
            st.success("Cleared Demonstration Data. Switched to Live Organization workspace.")
            st.rerun()
    with d3:
        confirm_live_wipe = st.checkbox("Confirm live data reset", value=False)
        if st.button("Reset Live Organization Data", disabled=not confirm_live_wipe, use_container_width=True):
            clear_live_organization_data(db_path=db_path)
            st.success("Cleared all Live Organization records.")
            st.rerun()
