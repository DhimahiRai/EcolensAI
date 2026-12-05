"""Main interactive sustainability dashboard page."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from core.analytics import run_full_analytics
from core.calculations import (
    MONTH_NAMES,
    build_standard_scenarios,
    summarize_consumption_series,
)
from core.database import get_recent_activity
from core.recommendations import generate_personalized_recommendations
from core.sample_data import load_demonstration_dataset
from core.ui_helpers import render_kpi_card, render_page_header


def _filter_records(
    df: pd.DataFrame,
    selected_year: str,
    selected_month: str,
) -> pd.DataFrame:
    if df.empty:
        return df
    filtered = df.copy()
    if selected_year != "All Years":
        filtered = filtered[filtered["year"] == int(selected_year)]
    if selected_month != "All Months":
        month_num = [k for k, v in MONTH_NAMES.items() if v == selected_month][0]
        filtered = filtered[filtered["month"] == month_num]
    return filtered.reset_index(drop=True)


def render(ctx: dict[str, Any]) -> None:
    render_page_header(
        "Sustainability Command Dashboard",
        "Monitor electricity consumption, estimated Scope 2 CO2 emissions, AI insights, and ESG readiness.",
    )

    org = ctx["org"]
    db_path = ctx["db_path"]
    active_factor = ctx["active_factor"]
    all_df: pd.DataFrame = ctx["records_df"]
    esg_eval = ctx["esg_eval"]

    if org is None:
        st.info(
            "Welcome to **EcoLens AI**. Register your organization profile to begin tracking "
            "electricity carbon emissions, or load the **15-month Indian Demonstration Dataset** "
            "to inspect all analytics and reporting features immediately."
        )
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Register Organization Profile", type="primary", use_container_width=True):
                st.session_state["active_page"] = "organization"
                st.rerun()
        with c2:
            if st.button("Explore Demonstration Dataset", use_container_width=True):
                load_demonstration_dataset(reset_existing=True, db_path=db_path)
                st.session_state["demo_mode"] = True
                st.rerun()
        return

    # Year and Month Filters
    years_available = (
        sorted(all_df["year"].unique().tolist(), reverse=True) if not all_df.empty else []
    )
    f1, f2, f3 = st.columns([1.2, 1.2, 2.0])
    with f1:
        year_options = ["All Years"] + [str(y) for y in years_available]
        selected_year = st.selectbox("Filter by Reporting Year", options=year_options, index=0)
    with f2:
        month_options = ["All Months"] + [MONTH_NAMES[m] for m in range(1, 13)]
        selected_month = st.selectbox("Filter by Month", options=month_options, index=0)
    with f3:
        st.caption("ACTIVE EMISSION FACTOR")
        st.markdown(
            f"**{active_factor['version_code']}** · `{active_factor['factor_value']:.3f} {active_factor['unit']}` "
            f"({active_factor['reporting_year']})"
        )

    filtered_df = _filter_records(all_df, selected_year, selected_month)
    summary = summarize_consumption_series(filtered_df)

    # KPI Row
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(
            label="Total Electricity",
            value=f"{summary['total_kwh']:,.1f} kWh",
            caption=f"Across {summary['record_count']} recorded month(s)",
            badge_text="DEMONSTRATION DATA" if ctx["is_demo"] else "Grid Metered Input",
            badge_kind="demo" if ctx["is_demo"] else "live",
        )
    with k2:
        render_kpi_card(
            label="Estimated CO2 Emissions",
            value=f"{summary['total_co2_kg']:,.1f} kg",
            caption=f"{summary['total_co2_tonnes']:,.3f} tCO2e (Scope 2 location-based)",
            badge_text="Estimated · Not Audited",
            badge_kind="estimate",
        )
    with k3:
        render_kpi_card(
            label="Avg Monthly Electricity",
            value=f"{summary['avg_monthly_kwh']:,.1f} kWh",
            caption=(
                f"Peak: {summary['peak_period']} ({summary['peak_kwh']:,.0f} kWh)"
                if summary["peak_period"]
                else "No monthly records in filter"
            ),
        )
    with k4:
        render_kpi_card(
            label="ESG Completeness",
            value=f"{esg_eval['completeness_pct']:.1f}%",
            caption=(
                f"{esg_eval['available_count']} Available · "
                f"{esg_eval['partial_count']} Partial · {esg_eval['missing_count']} Missing"
            ),
            badge_text="BRSR-Inspired Assessment",
            badge_kind="live",
        )

    st.markdown("<div style='height:0.75rem'></div>", unsafe_allow_html=True)

    if filtered_df.empty:
        st.warning(
            "No electricity consumption records match the current filter. "
            "Add records under **Electricity Data** or **Bill Upload**, or reset the year/month filters."
        )
        return

    # Charts Row 1: Monthly Electricity Trend & Monthly Carbon Emissions Trend
    c_left, c_right = st.columns(2)
    with c_left:
        fig_kwh = go.Figure()
        fig_kwh.add_trace(
            go.Bar(
                x=filtered_df["period_label"],
                y=filtered_df["kwh"],
                name="Electricity (kWh)",
                marker_color="#2E7D32",
                hovertemplate="%{x}<br><b>%{y:,.1f} kWh</b><extra></extra>",
            )
        )
        fig_kwh.update_layout(
            title="Monthly Electricity Consumption Trend",
            xaxis_title="Period",
            yaxis_title="Consumption (kWh)",
            template="plotly_white",
            height=340,
            margin=dict(l=20, r=20, t=45, b=25),
        )
        st.plotly_chart(fig_kwh, use_container_width=True)

    with c_right:
        fig_co2 = go.Figure()
        fig_co2.add_trace(
            go.Scatter(
                x=filtered_df["period_label"],
                y=filtered_df["co2_emissions_kg"],
                mode="lines+markers",
                name="Estimated CO2 (kg)",
                line=dict(color="#0F766E", width=3),
                marker=dict(size=7, color="#10B981"),
                fill="tozeroy",
                fillcolor="rgba(16, 185, 129, 0.14)",
                hovertemplate="%{x}<br><b>%{y:,.1f} kg CO2e</b><extra></extra>",
            )
        )
        fig_co2.update_layout(
            title="Monthly Estimated Carbon Emissions Trend",
            xaxis_title="Period",
            yaxis_title="Estimated CO2 (kg CO2e)",
            template="plotly_white",
            height=340,
            margin=dict(l=20, r=20, t=45, b=25),
        )
        st.plotly_chart(fig_co2, use_container_width=True)

    # Charts Row 2: Consumption vs Emissions Comparison & Scenario Comparison
    c2_left, c2_right = st.columns(2)
    with c2_left:
        fig_cmp = make_subplots(specs=[[{"secondary_y": True}]])
        fig_cmp.add_trace(
            go.Bar(
                x=filtered_df["period_label"],
                y=filtered_df["kwh"],
                name="Electricity (kWh)",
                marker_color="#86EFAC",
                marker_line_color="#15803D",
                marker_line_width=1,
            ),
            secondary_y=False,
        )
        fig_cmp.add_trace(
            go.Scatter(
                x=filtered_df["period_label"],
                y=filtered_df["co2_emissions_kg"],
                name="Estimated CO2 (kg)",
                mode="lines+markers",
                line=dict(color="#1B5E20", width=2.5),
            ),
            secondary_y=True,
        )
        fig_cmp.update_layout(
            title="Consumption vs. Estimated Emissions Comparison",
            template="plotly_white",
            height=340,
            margin=dict(l=20, r=20, t=45, b=25),
            legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0),
        )
        fig_cmp.update_yaxes(title_text="Electricity (kWh)", secondary_y=False)
        fig_cmp.update_yaxes(title_text="Estimated CO2 (kg)", secondary_y=True)
        st.plotly_chart(fig_cmp, use_container_width=True)

    with c2_right:
        scenarios = build_standard_scenarios(
            original_kwh=summary["total_kwh"],
            emission_factor_kg_per_kwh=float(active_factor["factor_value"]),
        )
        fig_sc = go.Figure()
        fig_sc.add_trace(
            go.Bar(
                x=[s.scenario_name for s in scenarios],
                y=[s.new_co2_kg for s in scenarios],
                name="Remaining CO2 (kg)",
                marker_color="#1B5E20",
            )
        )
        fig_sc.add_trace(
            go.Bar(
                x=[s.scenario_name for s in scenarios],
                y=[s.co2_avoided_kg for s in scenarios],
                name="Avoided CO2 (kg)",
                marker_color="#34D399",
            )
        )
        fig_sc.update_layout(
            title="What-If Reduction Scenario Comparison (Filtered Scope)",
            barmode="stack",
            yaxis_title="Estimated CO2 (kg CO2e)",
            template="plotly_white",
            height=340,
            margin=dict(l=20, r=20, t=45, b=25),
            legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0),
        )
        st.plotly_chart(fig_sc, use_container_width=True)

    # AI Analytics, High-Consumption Alerts, Recommendations, Reporting Status, Recent Activity
    analytics_res = run_full_analytics(
        filtered_df,
        active_factor_value=float(active_factor["factor_value"]),
    )
    recs = generate_personalized_recommendations(filtered_df, analytics_res, org)
    recent_events = get_recent_activity(int(org["id"]), limit=6, db_path=db_path)

    col_a, col_b = st.columns([1.25, 1.0])
    with col_a:
        st.markdown('<div class="eco-section-label">AI-Generated Insights</div>', unsafe_allow_html=True)
        for insight in analytics_res["insights"]:
            st.markdown(f"- {insight}")

        st.markdown('<div class="eco-section-label">High-Consumption Alerts</div>', unsafe_allow_html=True)
        anomalies = analytics_res["anomalies"]["anomalies"]
        if not analytics_res["anomalies"]["available"]:
            st.info(analytics_res["anomalies"]["message"])
        elif anomalies:
            for anom in anomalies:
                st.markdown(
                    f"""
                    <div class="eco-alert-high">
                        <strong>⚠ {anom.period_label} — {anom.kwh:,.1f} kWh</strong><br/>
                        {anom.reason}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            st.success("No abnormal high-consumption spikes detected in the filtered period.")

        st.markdown('<div class="eco-section-label">Suggested Energy-Saving Actions</div>', unsafe_allow_html=True)
        for rec in recs[:3]:
            st.markdown(
                f"""
                <div class="eco-rec-card">
                    <strong>[{rec.priority}] {rec.title}</strong> · <em>{rec.estimated_saving_pct}</em><br/>
                    <small>{rec.trigger_evidence}</small><br/>
                    <span>{rec.action_steps}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with col_b:
        st.markdown('<div class="eco-section-label">ESG Reporting Status</div>', unsafe_allow_html=True)
        st.progress(min(1.0, esg_eval["completeness_pct"] / 100.0))
        st.write(
            f"**{esg_eval['completeness_pct']:.1f}% complete** across "
            f"{esg_eval['applicable_count']} applicable electricity disclosure items."
        )
        if esg_eval["missing_items"]:
            st.caption("Missing items requiring attention:")
            for item in esg_eval["missing_items"][:4]:
                st.markdown(f"- ❌ {item['title']}")
        else:
            st.success("No items currently marked Missing.")

        st.markdown('<div class="eco-section-label">Recent Activity</div>', unsafe_allow_html=True)
        if recent_events:
            for ev in recent_events:
                ts_short = ev["timestamp"].replace("T", " ").replace("Z", " UTC")
                st.markdown(f"- **{ev['category']}**: {ev['description']}  \n  <small>{ts_short}</small>", unsafe_allow_html=True)
        else:
            st.caption("No recent activity logged yet.")
