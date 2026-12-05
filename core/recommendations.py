"""Pattern-driven electricity-saving recommendation engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from core.calculations import summarize_consumption_series


@dataclass(frozen=True)
class EnergyRecommendation:
    """Actionable electricity reduction measure grounded in observed consumption patterns."""

    title: str
    priority: str  # "High", "Medium", "Low"
    category: str
    trigger_evidence: str
    action_steps: str
    estimated_saving_pct: str


def generate_personalized_recommendations(
    records_df: pd.DataFrame,
    analytics_result: dict[str, Any],
    org_profile: dict[str, Any] | None = None,
) -> list[EnergyRecommendation]:
    """Generate tailored electricity-saving actions derived from observed patterns."""
    if records_df is None or len(records_df) < 2:
        count = 0 if records_df is None else len(records_df)
        return [
            EnergyRecommendation(
                title="Build Multi-Month Electricity Baseline First",
                priority="Medium",
                category="Data Readiness",
                trigger_evidence=(
                    f"Only {count} month(s) of electricity records available; at least 2–4 months "
                    "are needed to diagnose seasonal spikes, baseload waste, or anomalies."
                ),
                action_steps=(
                    "Enter historical monthly kWh figures in Electricity Data or upload past utility bills "
                    "in Bill Upload so EcoLens AI can tailor efficiency measures to your facility's profile."
                ),
                estimated_saving_pct="N/A (Baseline setup)",
            )
        ]

    recs: list[EnergyRecommendation] = []
    summary = summarize_consumption_series(records_df)
    trend = analytics_result.get("trend", {})
    anomalies = analytics_result.get("anomalies", {}).get("anomalies", [])
    industry = (org_profile or {}).get("industry", "Small Organization")
    avg_kwh = summary["avg_monthly_kwh"]

    # 1. Anomaly-triggered root-cause audit
    if anomalies:
        top_anom = max(anomalies, key=lambda a: a.pct_above_baseline)
        recs.append(
            EnergyRecommendation(
                title=f"Investigate Consumption Spike in {top_anom.period_label}",
                priority="High",
                category="Anomaly Remediation",
                trigger_evidence=(
                    f"{top_anom.period_label} reached {top_anom.kwh:,.0f} kWh "
                    f"(+{top_anom.pct_above_baseline:.1f}% above baseline; {top_anom.reason})"
                ),
                action_steps=(
                    "Audit equipment operating logs, HVAC chiller/compressor faults, power factor penalties, "
                    "and overtime shift hours during the flagged period to prevent recurrence."
                ),
                estimated_saving_pct="8% – 15% on peak months",
            )
        )

    # 2. Summer cooling spike check (Mar-Jun vs non-summer)
    summer_avg = trend.get("summer_avg_kwh")
    non_summer_avg = trend.get("non_summer_avg_kwh")
    if summer_avg and non_summer_avg and non_summer_avg > 0:
        summer_lift = ((summer_avg - non_summer_avg) / non_summer_avg) * 100.0
        if summer_lift >= 12.0:
            recs.append(
                EnergyRecommendation(
                    title="Optimize Cooling & HVAC Setpoints for Summer Peak Months",
                    priority="High",
                    category="HVAC & Thermal Management",
                    trigger_evidence=(
                        f"Summer months (Mar–Jun) average {summer_avg:,.0f} kWh vs {non_summer_avg:,.0f} kWh "
                        f"in cooler months (+{summer_lift:.1f}% seasonal surge)."
                    ),
                    action_steps=(
                        "Adopt BEE-recommended 24°C–25°C AC setpoints, clean condenser coils before March, "
                        "install occupancy timers in meeting/office zones, and apply solar-reflective film on west-facing glass."
                    ),
                    estimated_saving_pct="10% – 18% during Mar–Jun",
                )
            )

    # 3. Upward regression trend
    if trend.get("available") and trend.get("direction") == "increasing":
        recs.append(
            EnergyRecommendation(
                title="Arrest Upward Demand Creep with Monthly kWh Thresholds",
                priority="High",
                category="Load Management",
                trigger_evidence=(
                    f"Consumption is rising at +{trend['slope_kwh_per_month']:,.1f} kWh/month "
                    f"({trend['overall_change_pct']:+.1f}% overall regression change)."
                ),
                action_steps=(
                    "Set a monthly kWh alert threshold at 105% of your rolling 3-month average, "
                    "perform weekly off-hours walkthroughs to eliminate idle lighting/PC loads, and schedule preventive motor servicing."
                ),
                estimated_saving_pct="6% – 12% annually",
            )
        )

    # 4. Flat / high baseload pattern (low CV across months)
    cv_pct = trend.get("cv_pct")
    if cv_pct is not None and cv_pct < 12.0 and avg_kwh > 0:
        recs.append(
            EnergyRecommendation(
                title="Target Continuous Baseload & Always-On Equipment",
                priority="Medium",
                category="Baseload Efficiency",
                trigger_evidence=(
                    f"Monthly usage shows low variation (CV = {cv_pct:.1f}% around {avg_kwh:,.0f} kWh/month), "
                    "indicating steady always-on baseload rather than purely seasonal load."
                ),
                action_steps=(
                    "Audit overnight/weekend standby loads (UPS losses, server racks, water dispensers, signage, "
                    "and HVAC ventilation fans), and add smart timer switches for non-essential circuits."
                ),
                estimated_saving_pct="5% – 10% across all months",
            )
        )

    # 5. Tariff / cost-intensity trigger when billing INR is present
    cost_per_kwh = summary.get("avg_cost_per_kwh")
    if cost_per_kwh is not None and cost_per_kwh >= 8.5:
        recs.append(
            EnergyRecommendation(
                title="Reduce Effective Tariff & Evaluate Rooftop Solar Offset",
                priority="Medium",
                category="Tariff & Clean Procurement",
                trigger_evidence=(
                    f"Blended electricity cost is ₹{cost_per_kwh:.2f}/kWh across billed periods "
                    f"(total billed ₹{summary['total_bill_inr']:,.0f})."
                ),
                action_steps=(
                    "Inspect bills for power-factor penalties or excess-demand surcharges (install APFC capacitor bank if PF < 0.98) "
                    "and evaluate net-metered rooftop solar sizing against your daytime load."
                ),
                estimated_saving_pct="12% – 25% grid import reduction",
            )
        )

    # 6. Industry-contextual operational measure if fewer than 3 specific triggers fired
    if len(recs) < 3:
        industry_lower = industry.lower()
        if any(k in industry_lower for k in ("manufactur", "engineering", "workshop", "factory", "industrial")):
            recs.append(
                EnergyRecommendation(
                    title="Retrofit High-Runtime Motors & Lighting for Shopfloor Efficiency",
                    priority="Medium",
                    category="Equipment Upgrade",
                    trigger_evidence=(
                        f"Based on {industry} profile averaging {avg_kwh:,.0f} kWh/month "
                        f"(peak {summary['peak_period']}: {summary['peak_kwh']:,.0f} kWh)."
                    ),
                    action_steps=(
                        "Check air-compressor leakages, upgrade continuous-duty motors to IE3/IE4 or add VFDs on variable loads, "
                        "and replace older high-bay fixtures with LED luminaires."
                    ),
                    estimated_saving_pct="8% – 14% shopfloor kWh",
                )
            )
        else:
            recs.append(
                EnergyRecommendation(
                    title="Standardize LED Lighting, BLDC Fans & Power-Save IT Policies",
                    priority="Low",
                    category="Workplace Efficiency",
                    trigger_evidence=(
                        f"Based on {industry} profile averaging {avg_kwh:,.0f} kWh/month "
                        f"(peak {summary['peak_period']}: {summary['peak_kwh']:,.0f} kWh)."
                    ),
                    action_steps=(
                        "Transition remaining CFL/tube fixtures to high-efficacy LEDs, replace ceiling fans with 28W BLDC units, "
                        "and enforce automatic workstation sleep policies after 15 minutes of inactivity."
                    ),
                    estimated_saving_pct="5% – 9% overall kWh",
                )
            )

    return recs
