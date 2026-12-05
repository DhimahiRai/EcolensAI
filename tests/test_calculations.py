"""Tests for carbon footprint calculations, validation, and scenario modeling."""

import pandas as pd
import pytest

from core.calculations import (
    build_standard_scenarios,
    calculate_co2_emissions,
    calculate_what_if_scenario,
    summarize_consumption_series,
    validate_consumption_input,
)
from core.emission_factors import (
    get_default_factor_spec,
    validate_emission_factor_payload,
)


def test_default_cea_factor_and_co2_accuracy() -> None:
    default = get_default_factor_spec()
    assert default.version_code == "CEA-v22.0-FY2025-26"
    assert default.factor_value == 0.675
    assert default.unit == "kg CO2e/kWh"

    co2 = calculate_co2_emissions(1000.0, default.factor_value)
    assert co2 == pytest.approx(675.0, rel=1e-6)


def test_validation_rejects_negative_and_invalid_periods() -> None:
    with pytest.raises(ValueError, match="negative"):
        validate_consumption_input(month=5, year=2026, kwh=-10.0)

    with pytest.raises(ValueError, match="Month"):
        validate_consumption_input(month=13, year=2026, kwh=100.0)

    with pytest.raises(ValueError, match="Year"):
        validate_consumption_input(month=5, year=1995, kwh=100.0)

    with pytest.raises(ValueError, match="negative"):
        validate_consumption_input(month=5, year=2026, kwh=100.0, bill_amount_inr=-50.0)


def test_emission_factor_validation() -> None:
    valid = validate_emission_factor_payload(
        version_code="CEA-TEST-2027",
        source_name="Central Electricity Authority",
        reporting_year="FY 2026-27",
        factor_value=0.65,
    )
    assert valid["factor_value"] == 0.65

    with pytest.raises(ValueError, match="greater than zero"):
        validate_emission_factor_payload("BAD-1", "CEA Source", "2026", 0.0)

    with pytest.raises(ValueError, match="exceeds"):
        validate_emission_factor_payload("BAD-2", "CEA Source", "2026", 675.0)


def test_what_if_scenario_math() -> None:
    res = calculate_what_if_scenario(
        original_kwh=10000.0,
        emission_factor_kg_per_kwh=0.675,
        reduction_pct=20.0,
    )
    assert res.new_kwh == 8000.0
    assert res.kwh_saved == 2000.0
    assert res.original_co2_kg == pytest.approx(6750.0)
    assert res.new_co2_kg == pytest.approx(5400.0)
    assert res.co2_avoided_kg == pytest.approx(1350.0)
    assert res.co2_avoided_tonnes == pytest.approx(1.35)

    standard = build_standard_scenarios(10000.0, 0.675, custom_pct=15.0)
    assert [s.reduction_pct for s in standard] == [10.0, 20.0, 30.0, 15.0]


def test_dashboard_summary_metrics() -> None:
    df = pd.DataFrame(
        [
            {"year": 2026, "month": 1, "kwh": 1000.0, "co2_emissions_kg": 675.0, "bill_amount_inr": 9000.0},
            {"year": 2026, "month": 2, "kwh": 2000.0, "co2_emissions_kg": 1350.0, "bill_amount_inr": 18000.0},
        ]
    )
    summary = summarize_consumption_series(df)
    assert summary["record_count"] == 2
    assert summary["total_kwh"] == 3000.0
    assert summary["total_co2_kg"] == 2025.0
    assert summary["avg_monthly_kwh"] == 1500.0
    assert summary["peak_period"] == "Feb 2026"
    assert summary["lowest_period"] == "Jan 2026"
    assert summary["avg_cost_per_kwh"] == 9.0
