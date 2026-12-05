"""Tests for SQLite schema, organization profile, duplicate protection, and factor versioning."""

from pathlib import Path

import pytest

from core.calculations import DuplicatePeriodError
from core.database import (
    add_electricity_record,
    add_emission_factor,
    delete_electricity_record,
    get_active_emission_factor,
    get_electricity_records,
    get_organization,
    init_db,
    set_active_emission_factor,
    update_electricity_record,
    upsert_organization,
)
from core.sample_data import load_demonstration_dataset


def test_database_crud_duplicate_protection_and_recalculation(tmp_path: Path) -> None:
    db_path = tmp_path / "test_ecolens.db"
    init_db(db_path)

    org = upsert_organization(
        name="Narmada Tech Labs",
        industry="IT & Software Services Office",
        city="Bengaluru",
        state="Karnataka",
        reporting_year=2026,
        contact_email="ops@narmada.in",
        db_path=db_path,
    )
    assert org["name"] == "Narmada Tech Labs"
    org_id = int(org["id"])

    # Update organization profile
    org_updated = upsert_organization(
        name="Narmada Tech Labs Pvt. Ltd.",
        industry="IT & Software Services Office",
        city="Bengaluru",
        state="Karnataka",
        reporting_year=2026,
        db_path=db_path,
    )
    assert int(org_updated["id"]) == org_id
    assert org_updated["name"] == "Narmada Tech Labs Pvt. Ltd."

    active = get_active_emission_factor(db_path)
    assert active["version_code"] == "CEA-v22.0-FY2025-26"

    rec = add_electricity_record(
        org_id=org_id,
        month=3,
        year=2026,
        kwh=1200.0,
        bill_amount_inr=10500.0,
        notes="March bill",
        db_path=db_path,
    )
    assert rec["co2_emissions_kg"] == pytest.approx(1200.0 * 0.675)
    assert rec["emission_factor_version"] == "CEA-v22.0-FY2025-26"

    # Duplicate month/year must raise DuplicatePeriodError
    with pytest.raises(DuplicatePeriodError):
        add_electricity_record(org_id=org_id, month=3, year=2026, kwh=1300.0, db_path=db_path)

    # Add a new emission factor and activate it; existing record preserves historical factor unless asked
    custom_factor = add_emission_factor(
        version_code="CEA-CUSTOM-2027",
        source_name="Central Electricity Authority Custom Update",
        reporting_year="FY 2026-27",
        factor_value=0.650,
        make_active=True,
        db_path=db_path,
    )
    assert get_active_emission_factor(db_path)["id"] == custom_factor["id"]

    # Edit record kWh without changing factor -> recalculates with stored historical factor (0.675)
    edited = update_electricity_record(
        record_id=int(rec["id"]),
        org_id=org_id,
        month=3,
        year=2026,
        kwh=2000.0,
        db_path=db_path,
    )
    assert edited["emission_factor_version"] == "CEA-v22.0-FY2025-26"
    assert edited["co2_emissions_kg"] == pytest.approx(2000.0 * 0.675)

    # New record uses newly active factor (0.650)
    rec_apr = add_electricity_record(
        org_id=org_id,
        month=4,
        year=2026,
        kwh=1000.0,
        db_path=db_path,
    )
    assert rec_apr["emission_factor_version"] == "CEA-CUSTOM-2027"
    assert rec_apr["co2_emissions_kg"] == pytest.approx(650.0)

    df = get_electricity_records(org_id=org_id, db_path=db_path)
    assert len(df) == 2

    # Switch back active factor & verify delete
    set_active_emission_factor(int(active["id"]), db_path=db_path)
    assert delete_electricity_record(int(rec_apr["id"]), org_id=org_id, db_path=db_path) is True
    assert len(get_electricity_records(org_id=org_id, db_path=db_path)) == 1


def test_demo_data_isolation(tmp_path: Path) -> None:
    db_path = tmp_path / "isolation.db"
    init_db(db_path)

    live_org = upsert_organization(
        name="Live Real Org",
        industry="Retail & Commercial Establishment",
        city="Jaipur",
        state="Rajasthan",
        reporting_year=2026,
        is_demo=False,
        db_path=db_path,
    )
    add_electricity_record(int(live_org["id"]), month=1, year=2026, kwh=500.0, db_path=db_path)

    demo_org = load_demonstration_dataset(reset_existing=True, db_path=db_path)
    assert demo_org["is_demo"] == 1

    live_after = get_organization(is_demo=False, db_path=db_path)
    assert live_after is not None
    assert live_after["name"] == "Live Real Org"
    assert len(get_electricity_records(int(live_after["id"]), db_path=db_path)) == 1
    assert len(get_electricity_records(int(demo_org["id"]), db_path=db_path)) == 15
