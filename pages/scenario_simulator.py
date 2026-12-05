"""What-if electricity reduction scenario simulator page."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.calculations import build_standard_scenarios, summarize_consumption_series
from core.database import list_scenario_simulations, save_scenario_simulation
from core.ui_helpers import render_kpi_card, render_page_header, require_organization


def render(ctx: dict[str, Any]) -> None:
    render_page_header(
        "What-If Electricity Reduction Simulator",
        "Simulate 10%, 20%, 30%, or custom electricity reduction targets and quantify avoided CO2 emissions.",
    )

    if not require_organization(ctx):
        return

    org = ctx["org"]
    org_id = int(org["id"])
    db_path = ctx["db_path"]
    df: pd.DataFrame = ctx["records_df"]
    active_factor = ctx["active_factor"]
    factor_val = float(active_factor["factor_value"])

    # Baseline selection
    years = sorted(df["year"].unique().tolist(), reverse=True) if not df.empty else []
    baseline_options: dict[str, tuple[int | None, float]] = {}
    if not df.empty:
        all_sum = summarize_consumption_series(df)
        baseline_options[f"All Recorded Months ({all_sum['total_kwh']:,.1f} kWh)"] = (
            None,
            all_sum["total_kwh"],
        )
        for y in years:
            y_sum = summarize_consumption_series(df[df["year"] == y])
            baseline_options[f"Year {y} Total ({y_sum['total_kwh']:,.1f} kWh)"] = (
                int(y),
                y_sum["total_kwh"],
            )
    baseline_options["Custom Baseline (Enter kWh manually)"] = (None, 120000.0)

    c1, c2 = st.columns([1.4, 1.0])
    with c1:
        chosen_base_label = st.selectbox("Select Consumption Baseline", options=list(baseline_options.keys()))
        base_year, preset_kwh = baseline_options[chosen_base_label]
        if chosen_base_label.startswith("Custom Baseline"):
            base_kwh = st.number_input(
                "Custom Baseline Consumption (kWh)",
                min_value=0.0,
                value=preset_kwh,
                step=500.0,
                format="%.1f",
            )
        else:
            base_kwh = preset_kwh
    with c2:
        custom_pct = st.slider(
            "Custom Reduction Target (%)",
            min_value=1.0,
            max_value=80.0,
            value=15.0,
            step=0.5,
        )

    scenarios = build_standard_scenarios(
        original_kwh=float(base_kwh),
        emission_factor_kg_per_kwh=factor_val,
        custom_pct=float(custom_pct),
    )

    custom_sc = scenarios[-1] if scenarios[-1].reduction_pct not in (10.0, 20.0, 30.0) else scenarios[0]
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(
            "Original Consumption",
            f"{custom_sc.original_kwh:,.1f} kWh",
            f"Original CO2: {custom_sc.original_co2_kg:,.1f} kg",
        )
    with k2:
        render_kpi_card(
            f"Reduced ({custom_sc.reduction_pct:g}%)",
            f"{custom_sc.new_kwh:,.1f} kWh",
            f"New CO2: {custom_sc.new_co2_kg:,.1f} kg",
        )
    with k3:
        render_kpi_card(
            "Electricity Saved",
            f"{custom_sc.kwh_saved:,.1f} kWh",
            "Projected kWh reduction",
        )
    with k4:
        render_kpi_card(
            "CO2 Avoided",
            f"{custom_sc.co2_avoided_kg:,.1f} kg",
            f"{custom_sc.co2_avoided_tonnes:,.3f} tCO2e avoided",
            badge_text=f"Factor {active_factor['version_code']}",
            badge_kind="estimate",
        )

    # Comparison Table & Chart
    sc_df = pd.DataFrame(
        [
            {
                "Scenario": s.scenario_name,
                "Reduction (%)": s.reduction_pct,
                "Original (kWh)": s.original_kwh,
                "Reduced (kWh)": s.new_kwh,
                "Electricity Saved (kWh)": s.kwh_saved,
                "Original CO2 (kg)": s.original_co2_kg,
                "Reduced CO2 (kg)": s.new_co2_kg,
                "CO2 Avoided (kg)": s.co2_avoided_kg,
            }
            for s in scenarios
        ]
    )
    st.dataframe(sc_df, use_container_width=True, hide_index=True)

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=[s.scenario_name for s in scenarios],
            y=[s.new_co2_kg for s in scenarios],
            name="Estimated Emissions After Reduction (kg CO2e)",
            marker_color="#1B5E20",
        )
    )
    fig.add_trace(
        go.Bar(
            x=[s.scenario_name for s in scenarios],
            y=[s.co2_avoided_kg for s in scenarios],
            name="Estimated CO2 Avoided (kg CO2e)",
            marker_color="#34D399",
        )
    )
    fig.update_layout(
        title="Scenario Comparison — Remaining vs. Avoided CO2 Emissions",
        barmode="stack",
        xaxis_title="Reduction Scenario",
        yaxis_title="Estimated CO2 (kg CO2e)",
        template="plotly_white",
        height=350,
    )
    st.plotly_chart(fig, use_container_width=True)

    # Save Scenario Snapshot
    st.markdown("---")
    st.subheader("Save a Scenario Snapshot")
    with st.form("save_scenario_form"):
        sc_choices = {s.scenario_name: s for s in scenarios}
        selected_sc_name = st.selectbox("Choose scenario to save", options=list(sc_choices.keys()))
        custom_label = st.text_input(
            "Snapshot Label",
            value=f"{selected_sc_name} ({base_year or 'Baseline'})",
        )
        save_sc_btn = st.form_submit_button("Save Scenario Snapshot", type="primary")

    if save_sc_btn:
        chosen_s = sc_choices[selected_sc_name]
        save_scenario_simulation(
            org_id=org_id,
            scenario_name=custom_label or chosen_s.scenario_name,
            base_year=base_year,
            base_kwh=chosen_s.original_kwh,
            reduction_pct=chosen_s.reduction_pct,
            new_kwh=chosen_s.new_kwh,
            kwh_saved=chosen_s.kwh_saved,
            emission_factor_version=str(active_factor["version_code"]),
            emission_factor_value=factor_val,
            original_co2_kg=chosen_s.original_co2_kg,
            new_co2_kg=chosen_s.new_co2_kg,
            co2_avoided_kg=chosen_s.co2_avoided_kg,
            db_path=db_path,
        )
        st.success(f"Saved scenario '{custom_label}' to database.")
        st.rerun()

    saved_list = list_scenario_simulations(org_id=org_id, db_path=db_path)
    if saved_list:
        st.subheader("Saved Scenario History")
        hist_df = pd.DataFrame(saved_list)[
            [
                "scenario_name",
                "base_kwh",
                "reduction_pct",
                "new_kwh",
                "kwh_saved",
                "co2_avoided_kg",
                "emission_factor_version",
                "created_at",
            ]
        ]
        hist_df.columns = [
            "Scenario Name",
            "Base (kWh)",
            "Reduction (%)",
            "Target (kWh)",
            "Saved (kWh)",
            "CO2 Avoided (kg)",
            "Factor Version",
            "Saved At (UTC)",
        ]
        st.dataframe(hist_df, use_container_width=True, hide_index=True)
