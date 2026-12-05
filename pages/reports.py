"""Downloadable PDF sustainability reports and CSV exports page."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd
import streamlit as st

from core.analytics import run_full_analytics
from core.calculations import build_standard_scenarios, summarize_consumption_series
from core.database import list_generated_reports, log_generated_report
from core.recommendations import generate_personalized_recommendations
from core.report_generator import generate_csv_export, generate_pdf_report
from core.ui_helpers import render_page_header, require_organization


def render(ctx: dict[str, Any]) -> None:
    render_page_header(
        "Sustainability Reports & Exports",
        "Generate presentation-ready ReportLab PDF sustainability reports and CSV electricity logs.",
    )

    if not require_organization(ctx):
        return

    org = ctx["org"]
    org_id = int(org["id"])
    db_path = ctx["db_path"]
    all_df: pd.DataFrame = ctx["records_df"]
    active_factor = ctx["active_factor"]
    esg_eval = ctx["esg_eval"]

    years = sorted(all_df["year"].unique().tolist(), reverse=True) if not all_df.empty else []
    c1, c2 = st.columns(2)
    with c1:
        year_choice = st.selectbox(
            "Reporting Scope",
            options=["All Recorded Periods"] + [str(y) for y in years],
            index=0,
        )
    with c2:
        custom_pct = st.number_input(
            "Additional Custom Reduction Scenario for Report (%)",
            min_value=1.0,
            max_value=80.0,
            value=15.0,
            step=1.0,
        )

    if year_choice == "All Recorded Periods":
        scoped_df = all_df
        scope_year_int: int | None = int(org["reporting_year"])
        period_label = (
            f"All Recorded Periods ({scoped_df['period_label'].iloc[0]} – {scoped_df['period_label'].iloc[-1]})"
            if not scoped_df.empty
            else f"Reporting Year {org['reporting_year']} (No monthly records)"
        )
    else:
        scope_year_int = int(year_choice)
        scoped_df = all_df[all_df["year"] == scope_year_int].copy()
        period_label = f"Calendar Year {scope_year_int}"

    summary = summarize_consumption_series(scoped_df)
    analytics_res = run_full_analytics(
        scoped_df,
        active_factor_value=float(active_factor["factor_value"]),
    )
    recs = generate_personalized_recommendations(scoped_df, analytics_res, org)
    scenarios = (
        build_standard_scenarios(
            original_kwh=summary["total_kwh"],
            emission_factor_kg_per_kwh=float(active_factor["factor_value"]),
            custom_pct=float(custom_pct),
        )
        if summary["total_kwh"] > 0
        else []
    )

    st.info(
        f"**Report Preview Scope:** {period_label} · **{summary['record_count']}** month(s) · "
        f"**{summary['total_kwh']:,.1f} kWh** · **{summary['total_co2_kg']:,.1f} kg CO2e** · "
        f"ESG Completeness **{esg_eval['completeness_pct']:.1f}%**."
    )

    date_slug = datetime.now(timezone.utc).strftime("%Y%m%d")
    org_slug = "".join(ch if ch.isalnum() else "_" for ch in org["name"])[:30].strip("_") or "EcoLens"
    pdf_filename = f"EcoLens_Report_{org_slug}_{date_slug}.pdf"
    csv_filename = f"EcoLens_Electricity_Data_{org_slug}_{date_slug}.csv"

    col_pdf, col_csv = st.columns(2)
    with col_pdf:
        if st.button("Build PDF Sustainability Report", type="primary", use_container_width=True):
            pdf_bytes = generate_pdf_report(
                org_profile=org,
                reporting_period_label=period_label,
                records_df=scoped_df,
                active_factor=active_factor,
                analytics_result=analytics_res,
                esg_evaluation=esg_eval,
                scenarios=scenarios,
                recommendations=recs,
                is_demo=ctx["is_demo"],
            )
            st.session_state["ready_pdf_bytes"] = pdf_bytes
            st.session_state["ready_pdf_name"] = pdf_filename
            log_generated_report(
                org_id=org_id,
                report_type="PDF",
                reporting_year=scope_year_int,
                filename=pdf_filename,
                summary_notes=f"{period_label} | {summary['total_kwh']:,.1f} kWh",
                db_path=db_path,
            )
            st.success("PDF report generated and ready to download below.")

        if st.session_state.get("ready_pdf_bytes"):
            st.download_button(
                label="Download PDF Sustainability Report",
                data=st.session_state["ready_pdf_bytes"],
                file_name=st.session_state.get("ready_pdf_name", pdf_filename),
                mime="application/pdf",
                use_container_width=True,
            )

    with col_csv:
        if st.button("Prepare CSV Electricity Export", use_container_width=True):
            csv_bytes = generate_csv_export(scoped_df)
            st.session_state["ready_csv_bytes"] = csv_bytes
            st.session_state["ready_csv_name"] = csv_filename
            log_generated_report(
                org_id=org_id,
                report_type="CSV",
                reporting_year=scope_year_int,
                filename=csv_filename,
                summary_notes=f"{summary['record_count']} records exported",
                db_path=db_path,
            )
            st.success("CSV export prepared and ready to download below.")

        if st.session_state.get("ready_csv_bytes"):
            st.download_button(
                label="Download CSV Electricity Data",
                data=st.session_state["ready_csv_bytes"],
                file_name=st.session_state.get("ready_csv_name", csv_filename),
                mime="text/csv",
                use_container_width=True,
            )

    st.markdown("---")
    st.subheader("Generated Report History")
    history = list_generated_reports(org_id=org_id, db_path=db_path)
    if history:
        hist_df = pd.DataFrame(history)[
            ["id", "report_type", "filename", "reporting_year", "summary_notes", "created_at"]
        ]
        hist_df.columns = ["ID", "Format", "Filename", "Year", "Summary", "Generated At (UTC)"]
        st.dataframe(hist_df, use_container_width=True, hide_index=True)
    else:
        st.caption("No reports generated yet.")
