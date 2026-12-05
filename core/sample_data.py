"""Isolated demonstration dataset for a fictional small Indian organization."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from core.calculations import build_standard_scenarios
from core.database import (
    DEFAULT_DB_PATH,
    add_electricity_record,
    clear_demo_data,
    get_active_emission_factor,
    get_electricity_records,
    get_organization,
    save_scenario_simulation,
    save_uploaded_bill,
    upsert_esg_responses_bulk,
    upsert_organization,
)

DEMO_ORGANIZATION = {
    "name": "Sahyadri Precision Components Pvt. Ltd. (DEMONSTRATION DATA)",
    "industry": "Small Manufacturing & Light Engineering",
    "city": "Pune",
    "state": "Maharashtra",
    "contact_email": "sustainability-demo@sahyadri-example.in",
    "contact_phone": "+91-20-2555-0148",
    "reporting_year": 2026,
}

# 15 months (Oct 2025 - Dec 2026): includes seasonal summer lift and a May 2026 anomaly spike
DEMO_MONTHLY_RECORDS: tuple[dict[str, Any], ...] = (
    {"year": 2025, "month": 10, "kwh": 10420.0, "bill_amount_inr": 94820.0, "notes": "DEMONSTRATION DATA — Post-monsoon baseline operations"},
    {"year": 2025, "month": 11, "kwh": 10180.0, "bill_amount_inr": 92640.0, "notes": "DEMONSTRATION DATA — Mild winter shift schedule"},
    {"year": 2025, "month": 12, "kwh": 10350.0, "bill_amount_inr": 94185.0, "notes": "DEMONSTRATION DATA — Standard Q4 production"},
    {"year": 2026, "month": 1, "kwh": 10640.0, "bill_amount_inr": 96824.0, "notes": "DEMONSTRATION DATA — New year order ramp-up"},
    {"year": 2026, "month": 2, "kwh": 10890.0, "bill_amount_inr": 99099.0, "notes": "DEMONSTRATION DATA — Pre-summer CNC workload"},
    {"year": 2026, "month": 3, "kwh": 12150.0, "bill_amount_inr": 110565.0, "notes": "DEMONSTRATION DATA — Early summer HVAC load increase"},
    {"year": 2026, "month": 4, "kwh": 12980.0, "bill_amount_inr": 118118.0, "notes": "DEMONSTRATION DATA — Peak summer cooling demand"},
    {"year": 2026, "month": 5, "kwh": 17240.0, "bill_amount_inr": 162056.0, "notes": "DEMONSTRATION DATA — Anomalous spike: heatwave + chiller fault + overtime"},
    {"year": 2026, "month": 6, "kwh": 12460.0, "bill_amount_inr": 113386.0, "notes": "DEMONSTRATION DATA — Chiller serviced; monsoon onset"},
    {"year": 2026, "month": 7, "kwh": 11380.0, "bill_amount_inr": 103558.0, "notes": "DEMONSTRATION DATA — Monsoon operations"},
    {"year": 2026, "month": 8, "kwh": 11520.0, "bill_amount_inr": 104832.0, "notes": "DEMONSTRATION DATA — Steady two-shift operations"},
    {"year": 2026, "month": 9, "kwh": 11790.0, "bill_amount_inr": 107289.0, "notes": "DEMONSTRATION DATA — Humid late-monsoon load"},
    {"year": 2026, "month": 10, "kwh": 11960.0, "bill_amount_inr": 108836.0, "notes": "DEMONSTRATION DATA — Festive dispatch batch"},
    {"year": 2026, "month": 11, "kwh": 11610.0, "bill_amount_inr": 105651.0, "notes": "DEMONSTRATION DATA — Normal November output"},
    {"year": 2026, "month": 12, "kwh": 11840.0, "bill_amount_inr": 107744.0, "notes": "DEMONSTRATION DATA — Year-end production cycle"},
)

DEMO_ESG_RESPONSES: dict[str, dict[str, str]] = {
    "electricity_records": {
        "status": "Available",
        "evidence_notes": "DEMONSTRATION DATA: 15 months of MSEDCL utility bills logged.",
    },
    "monthly_tracking": {
        "status": "Available",
        "evidence_notes": "DEMONSTRATION DATA: Continuous monthly tracking for 2026.",
    },
    "renewable_nonrenewable_split": {
        "status": "Missing",
        "evidence_notes": "DEMONSTRATION DATA: Facility currently relies 100% on grid supply; solar feasibility pending.",
    },
    "scope2_ghg_emissions": {
        "status": "Available",
        "evidence_notes": "DEMONSTRATION DATA: Estimated monthly and annual Scope 2 kg CO2e computed.",
    },
    "calculation_methodology": {
        "status": "Available",
        "evidence_notes": "DEMONSTRATION DATA: Location-based Scope 2 method (kWh × CEA grid factor).",
    },
    "emission_factor_metadata": {
        "status": "Available",
        "evidence_notes": "DEMONSTRATION DATA: CEA CO2 Baseline Database Version 22.0 (FY 2025-26) documented.",
    },
    "reduction_targets": {
        "status": "Partially available",
        "evidence_notes": "DEMONSTRATION DATA: Draft 10% and 20% electricity reduction scenarios simulated; awaiting management sign-off.",
    },
    "efficiency_initiatives": {
        "status": "Partially available",
        "evidence_notes": "DEMONSTRATION DATA: Chiller coil servicing completed in June; LED bay retrofit partially done.",
    },
    "historical_comparisons": {
        "status": "Available",
        "evidence_notes": "DEMONSTRATION DATA: 15-month chronological comparison available in AI Analytics.",
    },
    "sustainability_improvements": {
        "status": "Missing",
        "evidence_notes": "DEMONSTRATION DATA: Formal quarterly energy review minutes not yet archived.",
    },
}


def load_demonstration_dataset(
    reset_existing: bool = True,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Load or refresh the isolated 15-month demonstration dataset without touching live data."""
    if reset_existing:
        clear_demo_data(db_path=db_path)

    existing_org = get_organization(is_demo=True, db_path=db_path)
    if existing_org is not None:
        existing_records = get_electricity_records(int(existing_org["id"]), db_path=db_path)
        if not existing_records.empty:
            return existing_org

    org = upsert_organization(
        name=DEMO_ORGANIZATION["name"],
        industry=DEMO_ORGANIZATION["industry"],
        city=DEMO_ORGANIZATION["city"],
        state=DEMO_ORGANIZATION["state"],
        reporting_year=int(DEMO_ORGANIZATION["reporting_year"]),
        contact_email=DEMO_ORGANIZATION["contact_email"],
        contact_phone=DEMO_ORGANIZATION["contact_phone"],
        is_demo=True,
        db_path=db_path,
    )
    org_id = int(org["id"])
    active_factor = get_active_emission_factor(db_path=db_path)

    sample_bill = save_uploaded_bill(
        org_id=org_id,
        filename="MSEDCL_May2026_Demo_Bill.pdf",
        file_type="pdf",
        file_size_bytes=48210,
        extraction_method="demo_seed",
        extraction_status="extracted",
        raw_text=(
            "DEMONSTRATION DATA — MSEDCL Electricity Bill | Consumer No: 170042891045 | "
            "Billing Month: May 2026 | Units Consumed: 17240 kWh | Total Amount Payable: Rs. 162,056.00"
        ),
        extracted_month=5,
        extracted_year=2026,
        extracted_kwh=17240.0,
        extracted_amount_inr=162056.0,
        consumer_number="170042891045",
        utility_provider="MSEDCL",
        confidence_note="DEMONSTRATION DATA sample bill entry.",
        db_path=db_path,
    )

    for rec in DEMO_MONTHLY_RECORDS:
        bill_ref = int(sample_bill["id"]) if (rec["year"] == 2026 and rec["month"] == 5) else None
        src_type = "bill_upload" if bill_ref is not None else "demo_seed"
        add_electricity_record(
            org_id=org_id,
            month=int(rec["month"]),
            year=int(rec["year"]),
            kwh=float(rec["kwh"]),
            bill_amount_inr=float(rec["bill_amount_inr"]),
            notes=str(rec["notes"]),
            source_type=src_type,
            bill_id=bill_ref,
            factor_id=int(active_factor["id"]),
            db_path=db_path,
        )

    upsert_esg_responses_bulk(org_id=org_id, responses=DEMO_ESG_RESPONSES, db_path=db_path)

    annual_2026_kwh = sum(
        float(r["kwh"]) for r in DEMO_MONTHLY_RECORDS if int(r["year"]) == 2026
    )
    scenarios = build_standard_scenarios(
        original_kwh=annual_2026_kwh,
        emission_factor_kg_per_kwh=float(active_factor["factor_value"]),
    )
    for sc in scenarios[:2]:
        save_scenario_simulation(
            org_id=org_id,
            scenario_name=f"{sc.scenario_name} (Demo 2026)",
            base_year=2026,
            base_kwh=sc.original_kwh,
            reduction_pct=sc.reduction_pct,
            new_kwh=sc.new_kwh,
            kwh_saved=sc.kwh_saved,
            emission_factor_version=str(active_factor["version_code"]),
            emission_factor_value=float(active_factor["factor_value"]),
            original_co2_kg=sc.original_co2_kg,
            new_co2_kg=sc.new_co2_kg,
            co2_avoided_kg=sc.co2_avoided_kg,
            db_path=db_path,
        )

    return org
