"""AI-powered electricity consumption trend, anomaly, forecast, and insight page."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.analytics import run_full_analytics
from core.recommendations import generate_personalized_recommendations
from core.ui_helpers import render_kpi_card, render_page_header, require_organization


def render(ctx: dict[str, Any]) -> None:
    render_page_header(
        "AI-Powered Electricity Analytics",
        "Explainable Scikit-learn trend regression, anomaly detection, demand forecasting, and tailored actions.",
    )

    if not require_organization(ctx):
        return

    df: pd.DataFrame = ctx["records_df"]
    active_factor = ctx["active_factor"]
    org = ctx["org"]

    if df.empty:
        st.info("Add monthly electricity consumption records first to run AI analytics.")
        return

    analytics = run_full_analytics(df, active_factor_value=float(active_factor["factor_value"]))
    trend = analytics["trend"]
    anomaly_res = analytics["anomalies"]
    forecast_res = analytics["forecast"]
    recs = generate_personalized_recommendations(df, analytics, org)

    # Natural-Language Insights Banner
    st.subheader("Natural-Language Sustainability Insights")
    for line in analytics["insights"]:
        st.markdown(f"- {line}")

    st.markdown("---")
    # 1. Trend Analysis
    st.subheader("1. Consumption Trend Analysis")
    if trend["available"]:
        t1, t2, t3, t4 = st.columns(4)
        with t1:
            render_kpi_card(
                "Trend Direction",
                trend["direction"].replace("_", " ").title(),
                f"Slope: {trend['slope_kwh_per_month']:+,.1f} kWh/month",
            )
        with t2:
            render_kpi_card(
                "Regression Fit (R²)",
                f"{trend['r2_score']:.3f}",
                f"Overall regression shift: {trend['overall_change_pct']:+.1f}%",
            )
        with t3:
            render_kpi_card(
                "Summer Avg (Mar–Jun)",
                f"{trend['summer_avg_kwh']:,.0f} kWh" if trend["summer_avg_kwh"] else "N/A",
                "Peak cooling season",
            )
        with t4:
            render_kpi_card(
                "Non-Summer Avg",
                f"{trend['non_summer_avg_kwh']:,.0f} kWh" if trend["non_summer_avg_kwh"] else "N/A",
                f"Variation (CV): {trend['cv_pct']:.1f}%",
            )
    else:
        st.warning(trend["message"])

    if trend["mom_changes"]:
        mom_df = pd.DataFrame(trend["mom_changes"])
        mom_df.columns = ["Period", "Previous Period", "MoM Delta (kWh)", "MoM Change (%)"]
        with st.expander("View Month-over-Month Comparison Table", expanded=False):
            st.dataframe(mom_df, use_container_width=True, hide_index=True)

    st.markdown("---")
    # 2. Anomaly Detection
    st.subheader("2. Anomaly Detection (High-Consumption Spikes)")
    if not anomaly_res["available"]:
        st.info(anomaly_res["message"])
    else:
        anomalies = anomaly_res["anomalies"]
        if anomalies:
            st.warning(anomaly_res["message"])
            for anom in anomalies:
                st.markdown(
                    f"""
                    <div class="eco-alert-high">
                        <strong>Flagged Period: {anom.period_label}</strong> —
                        {anom.kwh:,.1f} kWh ({anom.co2_emissions_kg:,.1f} kg CO2e est.)<br/>
                        <strong>Explanation:</strong> {anom.reason}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            st.success(anomaly_res["message"])

    st.markdown("---")
    # 3. Predictive Analysis
    st.subheader("3. Predictive Demand & Emissions Forecast (Estimated)")
    if not forecast_res["available"]:
        st.warning(forecast_res["message"])
    else:
        st.caption(forecast_res["message"])
        fc_points = forecast_res["forecasts"]
        hist_df = analytics["df"]

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=hist_df["period_label"],
                y=hist_df["kwh"],
                mode="lines+markers",
                name="Historical Actual (kWh)",
                line=dict(color="#1B5E20", width=2.8),
            )
        )

        # Highlight anomalies if present
        if anomaly_res["anomalies"]:
            fig.add_trace(
                go.Scatter(
                    x=[a.period_label for a in anomaly_res["anomalies"]],
                    y=[a.kwh for a in anomaly_res["anomalies"]],
                    mode="markers",
                    name="Flagged Anomaly",
                    marker=dict(color="#DC2626", size=12, symbol="diamond"),
                )
            )

        fc_labels = [f.period_label for f in fc_points]
        fc_vals = [f.predicted_kwh for f in fc_points]
        fc_upper = [f.upper_kwh for f in fc_points]
        fc_lower = [f.lower_kwh for f in fc_points]

        # Connect last historical point smoothly
        conn_x = [hist_df["period_label"].iloc[-1]] + fc_labels
        conn_y = [float(hist_df["kwh"].iloc[-1])] + fc_vals
        fig.add_trace(
            go.Scatter(
                x=conn_x,
                y=conn_y,
                mode="lines+markers",
                name="Estimated Forecast (kWh)",
                line=dict(color="#0F766E", width=2.5, dash="dash"),
            )
        )
        fig.add_trace(
            go.Scatter(
                x=fc_labels + fc_labels[::-1],
                y=fc_upper + fc_lower[::-1],
                fill="toself",
                fillcolor="rgba(16, 185, 129, 0.16)",
                line=dict(color="rgba(255,255,255,0)"),
                hoverinfo="skip",
                name="~80% Estimate Band",
            )
        )
        fig.update_layout(
            title="Historical Electricity Consumption & 3-Month Estimated Forecast",
            xaxis_title="Period",
            yaxis_title="Electricity (kWh)",
            template="plotly_white",
            height=360,
        )
        st.plotly_chart(fig, use_container_width=True)

        fc_df = pd.DataFrame(
            [
                {
                    "Forecast Period": f.period_label,
                    "Estimated kWh": f.predicted_kwh,
                    "Estimate Range (kWh)": f"{f.lower_kwh:,.0f} – {f.upper_kwh:,.0f}",
                    "Estimated CO2 (kg CO2e)": f.predicted_co2_kg,
                    "Classification": "Estimated Prediction (Not Metered)",
                }
                for f in fc_points
            ]
        )
        st.dataframe(fc_df, use_container_width=True, hide_index=True)

    st.markdown("---")
    # 4. Personalized Recommendations
    st.subheader("4. Personalized Electricity-Saving Recommendations")
    for rec in recs:
        st.markdown(
            f"""
            <div class="eco-rec-card">
                <strong>[{rec.priority} Priority · {rec.category}] {rec.title}</strong><br/>
                <strong>Observed Pattern:</strong> {rec.trigger_evidence}<br/>
                <strong>Recommended Action:</strong> {rec.action_steps}<br/>
                <small><strong>Estimated Potential Savings:</strong> {rec.estimated_saving_pct}</small>
            </div>
            """,
            unsafe_allow_html=True,
        )
