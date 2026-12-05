"""PDF sustainability report (ReportLab + Matplotlib charts) and CSV export generator."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    Image as RLImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from core.calculations import ScenarioResult, summarize_consumption_series

FOREST_GREEN = colors.HexColor("#1B5E20")
EMERALD = colors.HexColor("#10B981")
MINT_BG = colors.HexColor("#EDF7F1")
LIGHT_BORDER = colors.HexColor("#D1E5D8")
SLATE_TEXT = colors.HexColor("#1E293B")
MUTED_TEXT = colors.HexColor("#475569")
AMBER_BG = colors.HexColor("#FEF3C7")


def generate_csv_export(records_df: pd.DataFrame) -> bytes:
    """Export electricity consumption and Scope 2 emissions records to UTF-8 CSV bytes."""
    export_cols = [
        ("year", "Year"),
        ("month", "Month"),
        ("kwh", "Electricity_Consumption_kWh"),
        ("bill_amount_inr", "Bill_Amount_INR"),
        ("emission_factor_version", "Emission_Factor_Version"),
        ("emission_factor_value", "Emission_Factor_kg_CO2e_per_kWh"),
        ("co2_emissions_kg", "Estimated_CO2_Emissions_kg_CO2e"),
        ("measurement_type", "Measurement_Classification"),
        ("source_type", "Data_Source"),
        ("notes", "Notes"),
        ("updated_at", "Last_Updated_UTC"),
    ]
    if records_df is None or records_df.empty:
        empty_df = pd.DataFrame(columns=[label for _, label in export_cols])
        return empty_df.to_csv(index=False).encode("utf-8")

    df = records_df.copy()
    ordered = pd.DataFrame()
    for src_col, dest_col in export_cols:
        ordered[dest_col] = df[src_col] if src_col in df.columns else ""
    return ordered.to_csv(index=False).encode("utf-8")


def _render_monthly_chart_png(records_df: pd.DataFrame) -> bytes | None:
    """Render a dual-axis monthly electricity (kWh) and CO2 (kg) chart to PNG bytes."""
    if records_df is None or records_df.empty:
        return None

    df = records_df.sort_values(["year", "month"]).copy()
    labels = [
        f"{int(r.month):02d}/{str(int(r.year))[-2:]}" for r in df.itertuples(index=False)
    ]
    kwh_vals = pd.to_numeric(df["kwh"], errors="coerce").fillna(0.0).tolist()
    co2_vals = pd.to_numeric(df["co2_emissions_kg"], errors="coerce").fillna(0.0).tolist()

    fig, ax1 = plt.subplots(figsize=(7.2, 2.9), dpi=180)
    fig.patch.set_facecolor("white")
    ax1.set_facecolor("#FAFDFB")

    x = list(range(len(labels)))
    bars = ax1.bar(x, kwh_vals, width=0.55, color="#2E7D32", alpha=0.85, label="Electricity (kWh)")
    ax1.set_ylabel("Electricity (kWh)", color="#1B5E20", fontsize=9, fontweight="bold")
    ax1.tick_params(axis="y", labelcolor="#1B5E20", labelsize=8)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=35 if len(labels) > 8 else 0, fontsize=8, color="#334155")
    ax1.grid(axis="y", linestyle="--", alpha=0.35, color="#94A3B8")
    ax1.spines["top"].set_visible(False)

    ax2 = ax1.twinx()
    ax2.plot(
        x,
        co2_vals,
        color="#0F766E",
        marker="o",
        linewidth=2.0,
        markersize=4.5,
        label="Estimated CO2 (kg)",
    )
    ax2.set_ylabel("Estimated CO2 (kg CO2e)", color="#0F766E", fontsize=9, fontweight="bold")
    ax2.tick_params(axis="y", labelcolor="#0F766E", labelsize=8)
    ax2.spines["top"].set_visible(False)

    ax1.set_title(
        "Monthly Electricity Consumption & Estimated Scope 2 CO2 Emissions",
        fontsize=10,
        fontweight="bold",
        color="#16261E",
        pad=10,
    )
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper left", fontsize=7.5, frameon=True)

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=180)
    plt.close(fig)
    return buf.getvalue()


def _render_scenario_chart_png(scenarios: list[ScenarioResult]) -> bytes | None:
    """Render a horizontal comparison chart of CO2 avoided across reduction scenarios."""
    if not scenarios:
        return None

    names = [s.scenario_name for s in scenarios]
    new_co2 = [s.new_co2_kg for s in scenarios]
    avoided = [s.co2_avoided_kg for s in scenarios]

    fig, ax = plt.subplots(figsize=(7.2, 2.5), dpi=180)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("#FAFDFB")

    y_pos = list(range(len(names)))
    ax.barh(y_pos, new_co2, color="#1B5E20", alpha=0.85, height=0.52, label="Remaining Emissions (kg CO2e)")
    ax.barh(
        y_pos,
        avoided,
        left=new_co2,
        color="#A7F3D0",
        edgecolor="#059669",
        height=0.52,
        label="Avoided Emissions (kg CO2e)",
    )
    ax.set_yticks(y_pos)
    ax.set_yticklabels(names, fontsize=8.5, color="#1E293B")
    ax.invert_yaxis()
    ax.set_xlabel("Estimated Emissions (kg CO2e)", fontsize=9, color="#334155")
    ax.set_title("Electricity Reduction Scenarios — CO2e Impact Comparison", fontsize=10, fontweight="bold", color="#16261E")
    ax.grid(axis="x", linestyle="--", alpha=0.35, color="#94A3B8")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower right", fontsize=7.5, frameon=True)

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=180)
    plt.close(fig)
    return buf.getvalue()


def _styled_table(data: list[list[Any]], col_widths: list[float]) -> Table:
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), FOREST_GREEN),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                ("TOPPADDING", (0, 0), (-1, 0), 6),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("TEXTCOLOR", (0, 1), (-1, -1), SLATE_TEXT),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, MINT_BG]),
                ("GRID", (0, 0), (-1, -1), 0.4, LIGHT_BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 1), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 4),
            ]
        )
    )
    return table


def generate_pdf_report(
    org_profile: dict[str, Any],
    reporting_period_label: str,
    records_df: pd.DataFrame,
    active_factor: dict[str, Any],
    analytics_result: dict[str, Any],
    esg_evaluation: dict[str, Any],
    scenarios: list[ScenarioResult],
    recommendations: list[Any],
    is_demo: bool = False,
) -> bytes:
    """Build a complete PDF sustainability report covering all 11 required sections."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=1.6 * cm,
        rightMargin=1.6 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
        title=f"EcoLens AI Sustainability Report - {org_profile.get('name', 'Organization')}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "EcoTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=18,
        textColor=FOREST_GREEN,
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "EcoSubtitle",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=MUTED_TEXT,
        spaceAfter=10,
    )
    section_style = ParagraphStyle(
        "EcoSection",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11.5,
        textColor=FOREST_GREEN,
        spaceBefore=10,
        spaceAfter=5,
    )
    body_style = ParagraphStyle(
        "EcoBody",
        parent=styles["Normal"],
        fontSize=9,
        leading=13,
        textColor=SLATE_TEXT,
        spaceAfter=4,
    )
    cell_style = ParagraphStyle(
        "EcoCell",
        parent=styles["Normal"],
        fontSize=8,
        leading=10.5,
        textColor=SLATE_TEXT,
    )
    disclaimer_style = ParagraphStyle(
        "EcoDisclaimer",
        parent=styles["Normal"],
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#78350F"),
        backColor=AMBER_BG,
        borderPadding=6,
        spaceAfter=8,
    )

    elements: list[Any] = []
    generated_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    summary = summarize_consumption_series(records_df)

    # Header
    elements.append(Paragraph("EcoLens AI — Electricity Carbon & ESG Sustainability Report", title_style))
    elements.append(
        Paragraph(
            f"Generated on {generated_ts} | Scope: Purchased Grid Electricity (Scope 2 Location-Based) | India",
            subtitle_style,
        )
    )
    if is_demo:
        elements.append(
            Paragraph(
                "<b>DEMONSTRATION DATA NOTICE:</b> This report was generated using isolated demonstration "
                "sample data for educational evaluation and does not represent verified organizational disclosures.",
                disclaimer_style,
            )
        )

    # 1. Organization Details & 2. Reporting Period
    elements.append(Paragraph("1. Organization Details & Reporting Period", section_style))
    org_table_data = [
        ["Field", "Details", "Field", "Details"],
        [
            Paragraph("<b>Organization</b>", cell_style),
            Paragraph(str(org_profile.get("name", "N/A")), cell_style),
            Paragraph("<b>Reporting Period</b>", cell_style),
            Paragraph(reporting_period_label, cell_style),
        ],
        [
            Paragraph("<b>Industry / Type</b>", cell_style),
            Paragraph(str(org_profile.get("industry", "N/A")), cell_style),
            Paragraph("<b>Location</b>", cell_style),
            Paragraph(f"{org_profile.get('city', '')}, {org_profile.get('state', '')}, India", cell_style),
        ],
        [
            Paragraph("<b>Contact</b>", cell_style),
            Paragraph(
                f"{org_profile.get('contact_email') or 'Not provided'} / {org_profile.get('contact_phone') or 'N/A'}",
                cell_style,
            ),
            Paragraph("<b>Measurement Basis</b>", cell_style),
            Paragraph("Estimated Scope 2 Grid Emissions (not independently audited)", cell_style),
        ],
    ]
    elements.append(_styled_table(org_table_data, [3.0 * cm, 5.9 * cm, 3.3 * cm, 5.6 * cm]))
    elements.append(Spacer(1, 6))

    # 3. Electricity Consumption Summary & 4. Carbon Emission Calculations
    elements.append(Paragraph("2. Electricity Consumption & Carbon Footprint Summary", section_style))
    kpi_data = [
        ["Metric", "Value", "Classification / Notes"],
        ["Recorded Months", str(summary["record_count"]), "Monthly periods in scope"],
        ["Total Electricity Consumed", f"{summary['total_kwh']:,.2f} kWh", "Purchased grid electricity"],
        ["Average Monthly Consumption", f"{summary['avg_monthly_kwh']:,.2f} kWh", "Arithmetic mean across recorded months"],
        [
            "Total Estimated CO2 Emissions",
            f"{summary['total_co2_kg']:,.2f} kg CO2e ({summary['total_co2_tonnes']:,.3f} tCO2e)",
            "Estimated using CEA grid factor",
        ],
        ["Average Monthly Emissions", f"{summary['avg_monthly_co2_kg']:,.2f} kg CO2e", "Monthly Scope 2 estimate"],
        [
            "Peak / Lowest Month",
            f"{summary['peak_period'] or 'N/A'} ({summary['peak_kwh']:,.1f} kWh) / "
            f"{summary['lowest_period'] or 'N/A'} ({summary['lowest_kwh']:,.1f} kWh)",
            "Observed range",
        ],
    ]
    elements.append(_styled_table(kpi_data, [5.4 * cm, 6.2 * cm, 6.2 * cm]))
    elements.append(Spacer(1, 6))

    # Monthly breakdown table
    if records_df is not None and not records_df.empty:
        elements.append(Paragraph("3. Monthly Consumption & Emission Calculations", section_style))
        monthly_rows: list[list[Any]] = [
            ["Period", "Electricity (kWh)", "Bill (INR)", "Factor Version", "Factor", "Estimated CO2 (kg)"]
        ]
        for row in records_df.sort_values(["year", "month"]).itertuples(index=False):
            bill_str = (
                f"INR {float(row.bill_amount_inr):,.0f}"
                if pd.notna(row.bill_amount_inr) and float(row.bill_amount_inr) >= 0
                else "—"
            )
            monthly_rows.append(
                [
                    f"{int(row.month):02d}/{int(row.year)}",
                    f"{float(row.kwh):,.1f}",
                    bill_str,
                    str(row.emission_factor_version),
                    f"{float(row.emission_factor_value):.3f}",
                    f"{float(row.co2_emissions_kg):,.2f}",
                ]
            )
        elements.append(_styled_table(monthly_rows, [2.1 * cm, 3.0 * cm, 2.7 * cm, 4.1 * cm, 2.2 * cm, 3.7 * cm]))
        elements.append(Spacer(1, 6))

    # 5. Emission Factor Source & Methodology
    elements.append(Paragraph("4. Emission Factor Source & Methodology", section_style))
    elements.append(
        Paragraph(
            "<b>Formula:</b> CO2 Emissions (kg CO2e) = Electricity Consumption (kWh) × Grid Emission Factor (kg CO2e/kWh).<br/>"
            f"<b>Active Grid Factor:</b> {active_factor['version_code']} — {active_factor['factor_value']:.3f} {active_factor['unit']}<br/>"
            f"<b>Authoritative Source:</b> {active_factor['source_name']}<br/>"
            f"<b>Factor Reporting Year:</b> {active_factor['reporting_year']}<br/>"
            "<b>Distinction Notice:</b> All emission outputs are <i>estimated Scope 2 location-based values</i> "
            "derived from utility kWh records and national grid averages, distinct from independently verified GHG audits.",
            body_style,
        )
    )

    # 6. Monthly Consumption Chart
    chart_png = _render_monthly_chart_png(records_df)
    if chart_png:
        elements.append(Paragraph("5. Monthly Consumption & Emissions Chart", section_style))
        elements.append(RLImage(io.BytesIO(chart_png), width=17.5 * cm, height=7.0 * cm))
        elements.append(Spacer(1, 4))

    # 7. AI-Assisted Observations
    elements.append(Paragraph("6. AI-Assisted Consumption & Forecast Observations", section_style))
    for insight in analytics_result.get("insights", []):
        elements.append(Paragraph(f"• {insight}", body_style))

    anomalies = analytics_result.get("anomalies", {}).get("anomalies", [])
    if anomalies:
        anom_rows: list[list[Any]] = [["Flagged Period", "kWh", "Z-Score", "Reasoning"]]
        for a in anomalies:
            anom_rows.append(
                [a.period_label, f"{a.kwh:,.1f}", f"{a.z_score:.2f}", Paragraph(a.reason, cell_style)]
            )
        elements.append(Spacer(1, 4))
        elements.append(_styled_table(anom_rows, [3.0 * cm, 2.5 * cm, 2.0 * cm, 10.3 * cm]))

    # 8. ESG Reporting Completeness & 9. Missing Information
    elements.append(Paragraph("7. ESG Reporting Completeness & Gap Analysis", section_style))
    elements.append(
        Paragraph(
            f"<b>Reporting Completeness Score:</b> {esg_evaluation['completeness_pct']:.1f}% "
            f"({esg_evaluation['available_count']} Available, {esg_evaluation['partial_count']} Partially available, "
            f"{esg_evaluation['missing_count']} Missing, {esg_evaluation['not_applicable_count']} Not applicable).",
            body_style,
        )
    )
    elements.append(Paragraph(esg_evaluation["disclaimer"], disclaimer_style))

    gap_items = esg_evaluation["missing_items"] + esg_evaluation["partial_items"]
    if gap_items:
        gap_rows: list[list[Any]] = [["Disclosure Item", "Status", "Recommended Closing Action"]]
        for g in gap_items:
            gap_rows.append(
                [
                    Paragraph(g["title"], cell_style),
                    g["status"],
                    Paragraph(g["recommended_action"], cell_style),
                ]
            )
        elements.append(_styled_table(gap_rows, [5.2 * cm, 3.0 * cm, 9.6 * cm]))
    else:
        elements.append(Paragraph("All applicable electricity ESG checklist items are currently marked Available.", body_style))

    # 10. Electricity Reduction Scenario Comparisons
    elements.append(Paragraph("8. Electricity Reduction Scenario Comparisons", section_style))
    if scenarios:
        sc_rows: list[list[Any]] = [
            ["Scenario", "Reduction", "Original (kWh)", "New (kWh)", "Saved (kWh)", "CO2 Avoided (kg)"]
        ]
        for s in scenarios:
            sc_rows.append(
                [
                    Paragraph(s.scenario_name, cell_style),
                    f"{s.reduction_pct:.1f}%",
                    f"{s.original_kwh:,.1f}",
                    f"{s.new_kwh:,.1f}",
                    f"{s.kwh_saved:,.1f}",
                    f"{s.co2_avoided_kg:,.1f}",
                ]
            )
        elements.append(_styled_table(sc_rows, [4.2 * cm, 2.0 * cm, 2.9 * cm, 2.9 * cm, 2.8 * cm, 3.0 * cm]))
        sc_chart = _render_scenario_chart_png(scenarios)
        if sc_chart:
            elements.append(Spacer(1, 5))
            elements.append(RLImage(io.BytesIO(sc_chart), width=17.2 * cm, height=6.0 * cm))
    else:
        elements.append(Paragraph("No consumption baseline available for scenario simulation.", body_style))

    # 11. Recommended Sustainability Actions
    elements.append(Paragraph("9. Recommended Sustainability Actions", section_style))
    if recommendations:
        rec_rows: list[list[Any]] = [["Priority", "Recommendation", "Evidence & Action Plan", "Est. Savings"]]
        for rec in recommendations:
            rec_rows.append(
                [
                    rec.priority,
                    Paragraph(f"<b>{rec.title}</b><br/><i>{rec.category}</i>", cell_style),
                    Paragraph(f"{rec.trigger_evidence}<br/><b>Action:</b> {rec.action_steps}", cell_style),
                    Paragraph(rec.estimated_saving_pct, cell_style),
                ]
            )
        elements.append(_styled_table(rec_rows, [1.8 * cm, 4.4 * cm, 8.8 * cm, 2.8 * cm]))
    else:
        elements.append(Paragraph("Add multi-month consumption records to generate tailored actions.", body_style))

    doc.build(elements)
    return buffer.getvalue()
