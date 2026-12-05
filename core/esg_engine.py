"""BRSR-inspired electricity ESG reporting gap analyzer and readiness scorer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class ESGChecklistItem:
    """Single electricity-focused disclosure check inspired by BRSR Principle 6."""

    item_key: str
    title: str
    brsr_reference: str
    description: str
    recommended_action: str


ESG_CHECKLIST_ITEMS: tuple[ESGChecklistItem, ...] = (
    ESGChecklistItem(
        item_key="electricity_records",
        title="Electricity Consumption Records",
        brsr_reference="BRSR Principle 6 — Essential Indicator 1 (Energy Consumption)",
        description="Maintains structured records of total grid electricity purchased (kWh) from utility bills or meter logs.",
        recommended_action="Enter monthly utility consumption in Electricity Data or upload electricity bills in Bill Upload.",
    ),
    ESGChecklistItem(
        item_key="monthly_tracking",
        title="Monthly Electricity Consumption Tracking",
        brsr_reference="BRSR Principle 6 — Periodic Energy Monitoring",
        description="Tracks electricity usage month-by-month across the reporting year without missing periods.",
        recommended_action="Log all 12 months of the reporting year to eliminate seasonal blind spots.",
    ),
    ESGChecklistItem(
        item_key="renewable_nonrenewable_split",
        title="Renewable vs. Non-Renewable Electricity Information",
        brsr_reference="BRSR Principle 6 — Energy Mix Disclosure",
        description="Identifies whether electricity is sourced solely from the grid or includes rooftop solar / green tariff supply.",
        recommended_action="Document rooftop solar kWh, green open-access certificates, or mark 'Not applicable' if 100% grid-supplied.",
    ),
    ESGChecklistItem(
        item_key="scope2_ghg_emissions",
        title="Electricity-Related GHG Emissions (Scope 2)",
        brsr_reference="BRSR Principle 6 — Essential Indicator 7 (Scope 2 Emissions)",
        description="Quantifies location-based Scope 2 greenhouse gas emissions (kg CO2e / tCO2e) from electricity consumption.",
        recommended_action="Verify calculated monthly and annual Scope 2 emissions in the Carbon Calculator module.",
    ),
    ESGChecklistItem(
        item_key="calculation_methodology",
        title="Emission Calculation Methodology",
        brsr_reference="BRSR Principle 6 — Methodology & Boundary Disclosure",
        description="Documents the formula (kWh × Grid Emission Factor), Scope 2 location-based boundary, and estimation caveats.",
        recommended_action="Include the methodology section from the EcoLens AI PDF report in internal sustainability records.",
    ),
    ESGChecklistItem(
        item_key="emission_factor_metadata",
        title="Emission Factor Source & Reporting Year",
        brsr_reference="BRSR Principle 6 — Emission Factor Traceability",
        description="Records the authoritative Indian grid emission factor source (CEA CO2 Baseline Database), version, and fiscal year.",
        recommended_action="Confirm and lock the CEA grid emission factor version in Settings before finalizing annual reports.",
    ),
    ESGChecklistItem(
        item_key="reduction_targets",
        title="Electricity Reduction Targets",
        brsr_reference="BRSR Principle 6 — Leadership Indicator (Targets & Commitments)",
        description="Establishes measurable electricity reduction targets (e.g., 10% or 20% annual kWh reduction).",
        recommended_action="Run and save a target scenario (10%, 20%, or 30%) in the What-If Scenario Simulator.",
    ),
    ESGChecklistItem(
        item_key="efficiency_initiatives",
        title="Energy Efficiency Initiatives",
        brsr_reference="BRSR Principle 6 — Energy Conservation Measures",
        description="Maintains records of operational efficiency steps such as LED retrofits, HVAC scheduling, or VFD upgrades.",
        recommended_action="Adopt and log tailored recommendations from the AI Analytics module.",
    ),
    ESGChecklistItem(
        item_key="historical_comparisons",
        title="Historical Consumption Comparisons",
        brsr_reference="BRSR Principle 6 — Year-over-Year & Month-over-Month Trend",
        description="Compares current electricity consumption and emissions against prior months or prior reporting years.",
        recommended_action="Maintain at least 6–12 months of chronological records and review AI trend analysis.",
    ),
    ESGChecklistItem(
        item_key="sustainability_improvements",
        title="Documented Sustainability Improvement Measures",
        brsr_reference="BRSR Principle 6 — Management Review & Action Plan",
        description="Documents governance notes, corrective actions for anomalous spikes, and periodic review summaries.",
        recommended_action="Export the EcoLens AI PDF sustainability report and archive corrective actions for high-usage months.",
    ),
)

BRSR_DISCLAIMER = (
    "BRSR-Inspired Internal Assessment Only: This checklist is an educational and internal "
    "readiness tool inspired by India's Business Responsibility and Sustainability Reporting (BRSR) "
    "electricity concepts. It does not constitute an official BRSR certification, assurance, or "
    "regulatory compliance determination."
)

STATUS_POINTS: dict[str, float | None] = {
    "Available": 1.0,
    "Partially available": 0.5,
    "Missing": 0.0,
    "Not applicable": None,
}


def get_system_evidence_hints(
    records_df: pd.DataFrame,
    active_factor: dict[str, Any] | None,
    saved_scenarios: list[dict[str, Any]] | None = None,
    generated_reports: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    """Generate factual system-observed hints to help the user complete the checklist."""
    count = int(len(records_df)) if records_df is not None else 0
    hints: dict[str, str] = {}

    hints["electricity_records"] = (
        f"System check: {count} monthly consumption record(s) logged."
        if count > 0
        else "System check: No electricity consumption records logged yet."
    )
    hints["monthly_tracking"] = (
        f"System check: {count} month(s) tracked (12+ recommended for full-year coverage)."
    )
    hints["renewable_nonrenewable_split"] = (
        "System check: EcoLens AI tracks grid electricity; document any rooftop solar or green tariff separately."
    )
    hints["scope2_ghg_emissions"] = (
        "System check: Scope 2 CO2e estimates computed automatically for all logged records."
        if count > 0
        else "System check: Log electricity records to compute Scope 2 CO2e estimates."
    )
    hints["calculation_methodology"] = (
        "System check: Location-based Scope 2 formula (kWh × CEA Grid Emission Factor) is documented."
    )
    if active_factor:
        hints["emission_factor_metadata"] = (
            f"System check: Active factor {active_factor['version_code']} "
            f"({active_factor['factor_value']} {active_factor['unit']}, {active_factor['reporting_year']})."
        )
    else:
        hints["emission_factor_metadata"] = "System check: No active emission factor selected."

    sim_count = len(saved_scenarios or [])
    hints["reduction_targets"] = (
        f"System check: {sim_count} reduction scenario(s) saved in Scenario Simulator."
        if sim_count > 0
        else "System check: No reduction target scenario saved yet."
    )
    hints["efficiency_initiatives"] = (
        "System check: Pattern-based efficiency recommendations available in AI Analytics."
        if count >= 2
        else "System check: Add at least 2 months of data to unlock tailored efficiency measures."
    )
    hints["historical_comparisons"] = (
        f"System check: {count} chronological period(s) available for comparison."
        if count >= 2
        else "System check: At least 2 months needed for month-over-month comparisons."
    )
    rep_count = len(generated_reports or [])
    hints["sustainability_improvements"] = (
        f"System check: {rep_count} sustainability report(s) exported."
        if rep_count > 0
        else "System check: No sustainability PDF/CSV report generated yet."
    )
    return hints


def evaluate_esg_completeness(
    saved_responses: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute reporting completeness percentage, missing items, partial items, and actions."""
    items_summary: list[dict[str, Any]] = []
    missing_items: list[dict[str, Any]] = []
    partial_items: list[dict[str, Any]] = []
    available_items: list[dict[str, Any]] = []
    na_items: list[dict[str, Any]] = []

    earned_points = 0.0
    applicable_count = 0

    for item in ESG_CHECKLIST_ITEMS:
        saved = saved_responses.get(item.item_key, {})
        status = saved.get("status", "Missing")
        if status not in STATUS_POINTS:
            status = "Missing"
        evidence_notes = saved.get("evidence_notes", "")

        points = STATUS_POINTS[status]
        if points is not None:
            applicable_count += 1
            earned_points += points

        entry = {
            "item_key": item.item_key,
            "title": item.title,
            "brsr_reference": item.brsr_reference,
            "description": item.description,
            "recommended_action": item.recommended_action,
            "status": status,
            "evidence_notes": evidence_notes,
        }
        items_summary.append(entry)

        if status == "Available":
            available_items.append(entry)
        elif status == "Partially available":
            partial_items.append(entry)
        elif status == "Missing":
            missing_items.append(entry)
        else:
            na_items.append(entry)

    completeness_pct = (
        round((earned_points / applicable_count) * 100.0, 1)
        if applicable_count > 0
        else 0.0
    )

    recommended_actions = [
        {
            "item_key": entry["item_key"],
            "title": entry["title"],
            "priority": "High" if entry["status"] == "Missing" else "Medium",
            "action": entry["recommended_action"],
        }
        for entry in (missing_items + partial_items)
    ]

    return {
        "completeness_pct": completeness_pct,
        "earned_points": round(earned_points, 1),
        "applicable_count": applicable_count,
        "total_items": len(ESG_CHECKLIST_ITEMS),
        "available_count": len(available_items),
        "partial_count": len(partial_items),
        "missing_count": len(missing_items),
        "not_applicable_count": len(na_items),
        "items": items_summary,
        "available_items": available_items,
        "partial_items": partial_items,
        "missing_items": missing_items,
        "not_applicable_items": na_items,
        "recommended_actions": recommended_actions,
        "disclaimer": BRSR_DISCLAIMER,
    }
