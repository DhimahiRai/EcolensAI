"""Carbon footprint calculator page using authoritative Indian CEA grid factors."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.calculations import calculate_co2_emissions, summarize_consumption_series
from core.database import list_emission_factors
from core.ui_helpers import render_kpi_card, render_page_header, require_organization


def render(ctx: dict[str, Any]) -> None:
    render_page_header(
        "Scope 2 Electricity Carbon Calculator",
        "Compute monthly and annual electricity-related carbon emissions using official CEA Indian grid factors.",
    )

    active_factor = ctx["active_factor"]
    all_factors = list_emission_factors(ctx["db_path"])

    # Methodology & Factor Documentation Card
    st.info(
        "**Calculation Formula:** `CO2 Emissions (kg CO2e) = Electricity Consumption (kWh) × Grid Emission Factor (kg CO2e/kWh)`\n\n"
        f"**Active Factor:** `{active_factor['version_code']}` — **{active_factor['factor_value']:.3f} {active_factor['unit']}**  \n"
        f"**Authoritative Source:** {active_factor['source_name']}  \n"
        f"**Reporting Year:** {active_factor['reporting_year']}  \n"
        "**Measurement Classification:** *Estimated Scope 2 Location-Based Emissions* (distinct from independently verified third-party audits)."
    )

    # Interactive Ad-Hoc / Verification Calculator
    with st.expander("Interactive Carbon Estimation Calculator (Ad-Hoc Check)", expanded=True):
        c1, c2 = st.columns([1.2, 1.8])
        with c1:
            sample_kwh = st.number_input(
                "Enter Electricity Consumption (kWh)",
                min_value=0.0,
                value=1000.0,
                step=100.0,
                format="%.2f",
            )
        with c2:
            factor_labels = {
                f"{f['version_code']} ({f['factor_value']:.3f} {f['unit']} — {f['reporting_year']})": f
                for f in all_factors
            }
            chosen_label = st.selectbox(
                "Select Grid Emission Factor Version",
                options=list(factor_labels.keys()),
                index=0,
            )
            chosen_factor = factor_labels[chosen_label]

        est_kg = calculate_co2_emissions(sample_kwh, float(chosen_factor["factor_value"]))
        est_tonnes = est_kg / 1000.0
        r1, r2, r3 = st.columns(3)
        with r1:
            render_kpi_card("Input Electricity", f"{sample_kwh:,.2f} kWh", "Entered consumption")
        with r2:
            render_kpi_card(
                "Estimated CO2 (kg)",
                f"{est_kg:,.2f} kg CO2e",
                f"Factor {chosen_factor['version_code']}",
                badge_text="Estimated Scope 2",
                badge_kind="estimate",
            )
        with r3:
            render_kpi_card("Estimated CO2 (tonnes)", f"{est_tonnes:,.4f} tCO2e", "Metric tonnes CO2e")

    st.markdown("---")
    if not require_organization(ctx):
        return

    df: pd.DataFrame = ctx["records_df"]
    if df.empty:
        st.info("Add monthly electricity records to view your organization's monthly and annual emissions summary.")
        return

    years = sorted(df["year"].unique().tolist(), reverse=True)
    selected_year = st.selectbox(
        "Select Year for Annual Summary",
        options=["All Recorded Years"] + [str(y) for y in years],
        index=0,
    )
    scoped_df = df if selected_year == "All Recorded Years" else df[df["year"] == int(selected_year)]
    summary = summarize_consumption_series(scoped_df)

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(
            "Annual / Scoped Electricity",
            f"{summary['total_kwh']:,.1f} kWh",
            f"{summary['record_count']} month(s) in scope",
        )
    with k2:
        render_kpi_card(
            "Annual / Scoped CO2",
            f"{summary['total_co2_kg']:,.1f} kg",
            f"{summary['total_co2_tonnes']:,.3f} tCO2e",
            badge_text="Estimated · Not Audited",
            badge_kind="estimate",
        )
    with k3:
        render_kpi_card(
            "Average Monthly CO2",
            f"{summary['avg_monthly_co2_kg']:,.1f} kg",
            f"Avg {summary['avg_monthly_kwh']:,.1f} kWh/month",
        )
    with k4:
        render_kpi_card(
            "Peak Emission Month",
            summary["peak_period"] or "N/A",
            f"{summary['peak_kwh']:,.1f} kWh",
        )

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=scoped_df["period_label"],
            y=scoped_df["co2_emissions_kg"],
            marker_color="#1B5E20",
            name="Estimated CO2 (kg CO2e)",
            hovertemplate="%{x}<br><b>%{y:,.2f} kg CO2e</b><extra></extra>",
        )
    )
    fig.update_layout(
        title="Monthly Estimated CO2 Emissions (kg CO2e)",
        xaxis_title="Period",
        yaxis_title="Estimated CO2 (kg CO2e)",
        template="plotly_white",
        height=330,
    )
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Stored Calculation Audit Trail (Preserving Historical Factor Versions)")
    audit_df = scoped_df[
        [
            "period_label",
            "kwh",
            "emission_factor_version",
            "emission_factor_value",
            "co2_emissions_kg",
            "measurement_type",
        ]
    ].copy()
    audit_df.columns = [
        "Period",
        "Consumption (kWh)",
        "Stored Factor Version",
        "Factor Value (kg/kWh)",
        "Estimated CO2 (kg CO2e)",
        "Classification",
    ]
    st.dataframe(audit_df, use_container_width=True, hide_index=True)
