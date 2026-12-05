"""Core validation, carbon emission calculations, and scenario math."""

from __future__ import annotations

import calendar
import math
from dataclasses import dataclass
from typing import Any

import pandas as pd

MONTH_NAMES: dict[int, str] = {i: calendar.month_name[i] for i in range(1, 13)}
MONTH_ABBRS: dict[int, str] = {i: calendar.month_abbr[i] for i in range(1, 13)}

MIN_VALID_YEAR = 2000
MAX_VALID_YEAR = 2100


class DuplicatePeriodError(ValueError):
    """Raised when an electricity record already exists for the same period."""


@dataclass(frozen=True)
class ScenarioResult:
    """Calculated electricity and emissions impact for a single reduction scenario."""

    scenario_name: str
    reduction_pct: float
    original_kwh: float
    new_kwh: float
    kwh_saved: float
    original_co2_kg: float
    new_co2_kg: float
    co2_avoided_kg: float
    co2_avoided_tonnes: float


def validate_month_year(month: int, year: int) -> tuple[int, int]:
    """Validate calendar month (1-12) and reporting year."""
    try:
        m = int(month)
        y = int(year)
    except (TypeError, ValueError) as exc:
        raise ValueError("Month and year must be valid integers.") from exc

    if not 1 <= m <= 12:
        raise ValueError(f"Invalid month '{m}'. Month must be between 1 and 12.")
    if not MIN_VALID_YEAR <= y <= MAX_VALID_YEAR:
        raise ValueError(
            f"Invalid year '{y}'. Year must be between {MIN_VALID_YEAR} and {MAX_VALID_YEAR}."
        )
    return m, y


def validate_consumption_input(
    month: int,
    year: int,
    kwh: float,
    bill_amount_inr: float | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Validate and normalize manual or bill-extracted electricity consumption inputs."""
    valid_month, valid_year = validate_month_year(month, year)

    try:
        numeric_kwh = float(kwh)
    except (TypeError, ValueError) as exc:
        raise ValueError("Electricity consumption (kWh) must be a valid number.") from exc

    if not math.isfinite(numeric_kwh) or numeric_kwh < 0:
        raise ValueError("Electricity consumption (kWh) cannot be negative or non-finite.")

    clean_bill: float | None = None
    if bill_amount_inr is not None and str(bill_amount_inr).strip() != "":
        try:
            numeric_bill = float(bill_amount_inr)
        except (TypeError, ValueError) as exc:
            raise ValueError("Electricity bill amount (INR) must be a valid number.") from exc
        if not math.isfinite(numeric_bill) or numeric_bill < 0:
            raise ValueError("Electricity bill amount (INR) cannot be negative.")
        clean_bill = round(numeric_bill, 2)

    clean_notes = (notes or "").strip()
    if len(clean_notes) > 1000:
        clean_notes = clean_notes[:1000]

    return {
        "month": valid_month,
        "year": valid_year,
        "kwh": round(numeric_kwh, 2),
        "bill_amount_inr": clean_bill,
        "notes": clean_notes,
    }


def calculate_co2_emissions(kwh: float, emission_factor_kg_per_kwh: float) -> float:
    """Compute Scope 2 location-based CO2 emissions (kg CO2e) from kWh and factor."""
    try:
        numeric_kwh = float(kwh)
        numeric_factor = float(emission_factor_kg_per_kwh)
    except (TypeError, ValueError) as exc:
        raise ValueError("Consumption and emission factor must be valid numbers.") from exc

    if not math.isfinite(numeric_kwh) or numeric_kwh < 0:
        raise ValueError("Electricity consumption (kWh) must be non-negative.")
    if not math.isfinite(numeric_factor) or numeric_factor <= 0:
        raise ValueError("Grid emission factor must be strictly positive.")

    return round(numeric_kwh * numeric_factor, 4)


def calculate_what_if_scenario(
    original_kwh: float,
    emission_factor_kg_per_kwh: float,
    reduction_pct: float,
    scenario_name: str | None = None,
) -> ScenarioResult:
    """Compute reduced electricity consumption and avoided emissions for a percentage reduction."""
    try:
        base_kwh = float(original_kwh)
        pct = float(reduction_pct)
    except (TypeError, ValueError) as exc:
        raise ValueError("Consumption and reduction percentage must be valid numbers.") from exc

    if not math.isfinite(base_kwh) or base_kwh < 0:
        raise ValueError("Base electricity consumption (kWh) must be non-negative.")
    if not math.isfinite(pct) or not 0 <= pct <= 100:
        raise ValueError("Reduction percentage must be between 0 and 100.")

    original_co2_kg = calculate_co2_emissions(base_kwh, emission_factor_kg_per_kwh)
    new_kwh = round(base_kwh * (1.0 - pct / 100.0), 2)
    kwh_saved = round(base_kwh - new_kwh, 2)
    new_co2_kg = calculate_co2_emissions(new_kwh, emission_factor_kg_per_kwh)
    co2_avoided_kg = round(original_co2_kg - new_co2_kg, 4)
    co2_avoided_tonnes = round(co2_avoided_kg / 1000.0, 4)

    label = scenario_name or f"{pct:g}% Reduction"
    return ScenarioResult(
        scenario_name=label,
        reduction_pct=round(pct, 2),
        original_kwh=round(base_kwh, 2),
        new_kwh=new_kwh,
        kwh_saved=kwh_saved,
        original_co2_kg=original_co2_kg,
        new_co2_kg=new_co2_kg,
        co2_avoided_kg=co2_avoided_kg,
        co2_avoided_tonnes=co2_avoided_tonnes,
    )


def build_standard_scenarios(
    original_kwh: float,
    emission_factor_kg_per_kwh: float,
    custom_pct: float | None = None,
) -> list[ScenarioResult]:
    """Build standard 10%, 20%, 30% reduction scenarios plus an optional custom scenario."""
    percentages: list[tuple[str, float]] = [
        ("10% Efficiency Target", 10.0),
        ("20% Efficiency Target", 20.0),
        ("30% Deep Decarbonization", 30.0),
    ]
    if custom_pct is not None:
        pct_val = round(float(custom_pct), 2)
        if pct_val not in (10.0, 20.0, 30.0):
            percentages.append((f"Custom ({pct_val:g}%)", pct_val))

    return [
        calculate_what_if_scenario(
            original_kwh=original_kwh,
            emission_factor_kg_per_kwh=emission_factor_kg_per_kwh,
            reduction_pct=pct,
            scenario_name=label,
        )
        for label, pct in percentages
    ]


def format_period_label(year: int, month: int) -> str:
    """Format (year, month) as e.g. 'Apr 2025'."""
    m, y = validate_month_year(month, year)
    return f"{MONTH_ABBRS[m]} {y}"


def summarize_consumption_series(records_df: pd.DataFrame) -> dict[str, Any]:
    """Summarize electricity consumption and emission metrics from a records DataFrame."""
    if records_df is None or records_df.empty:
        return {
            "record_count": 0,
            "total_kwh": 0.0,
            "total_co2_kg": 0.0,
            "total_co2_tonnes": 0.0,
            "avg_monthly_kwh": 0.0,
            "avg_monthly_co2_kg": 0.0,
            "peak_period": None,
            "peak_kwh": 0.0,
            "lowest_period": None,
            "lowest_kwh": 0.0,
            "total_bill_inr": 0.0,
            "avg_cost_per_kwh": None,
        }

    df = records_df.copy()
    df["kwh"] = pd.to_numeric(df["kwh"], errors="coerce").fillna(0.0)
    df["co2_emissions_kg"] = pd.to_numeric(df["co2_emissions_kg"], errors="coerce").fillna(0.0)

    total_kwh = round(float(df["kwh"].sum()), 2)
    total_co2_kg = round(float(df["co2_emissions_kg"].sum()), 2)
    count = int(len(df))

    peak_idx = df["kwh"].idxmax()
    low_idx = df["kwh"].idxmin()

    peak_row = df.loc[peak_idx]
    low_row = df.loc[low_idx]

    bill_series = pd.to_numeric(df.get("bill_amount_inr"), errors="coerce").dropna()
    total_bill_inr = round(float(bill_series.sum()), 2) if not bill_series.empty else 0.0
    billed_kwh = (
        float(df.loc[bill_series.index, "kwh"].sum()) if not bill_series.empty else 0.0
    )
    avg_cost_per_kwh = (
        round(total_bill_inr / billed_kwh, 2) if billed_kwh > 0 and total_bill_inr > 0 else None
    )

    return {
        "record_count": count,
        "total_kwh": total_kwh,
        "total_co2_kg": total_co2_kg,
        "total_co2_tonnes": round(total_co2_kg / 1000.0, 3),
        "avg_monthly_kwh": round(total_kwh / count, 2),
        "avg_monthly_co2_kg": round(total_co2_kg / count, 2),
        "peak_period": format_period_label(int(peak_row["year"]), int(peak_row["month"])),
        "peak_kwh": round(float(peak_row["kwh"]), 2),
        "lowest_period": format_period_label(int(low_row["year"]), int(low_row["month"])),
        "lowest_kwh": round(float(low_row["kwh"]), 2),
        "total_bill_inr": total_bill_inr,
        "avg_cost_per_kwh": avg_cost_per_kwh,
    }
