"""Authoritative Indian electricity grid emission factors and validation helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EmissionFactorSpec:
    """Metadata and numeric value for an Indian electricity grid emission factor."""

    version_code: str
    source_name: str
    reporting_year: str
    factor_value: float
    unit: str
    notes: str
    is_default: bool = False


AUTHORITATIVE_CEA_FACTORS: tuple[EmissionFactorSpec, ...] = (
    EmissionFactorSpec(
        version_code="CEA-v22.0-FY2025-26",
        source_name="Central Electricity Authority (CEA), Ministry of Power, Govt. of India — CO2 Baseline Database Version 22.0",
        reporting_year="FY 2025-26 (Published Aug 2026)",
        factor_value=0.675,
        unit="kg CO2e/kWh",
        notes=(
            "All-India Weighted Average Grid Emission Factor including renewable energy "
            "and cross-border transfers (0.675 tCO2/MWh = 0.675 kg CO2e/kWh). "
            "Standard location-based Scope 2 factor for India."
        ),
        is_default=True,
    ),
    EmissionFactorSpec(
        version_code="CEA-v21.0-FY2024-25",
        source_name="Central Electricity Authority (CEA), Ministry of Power, Govt. of India — CO2 Baseline Database Version 21.0",
        reporting_year="FY 2024-25 (Published Nov 2025)",
        factor_value=0.710,
        unit="kg CO2e/kWh",
        notes=(
            "All-India Weighted Average Grid Emission Factor including renewable energy "
            "(0.710 tCO2/MWh = 0.710 kg CO2e/kWh)."
        ),
        is_default=False,
    ),
    EmissionFactorSpec(
        version_code="CEA-v20.0-FY2023-24",
        source_name="Central Electricity Authority (CEA), Ministry of Power, Govt. of India — CO2 Baseline Database Version 20.0",
        reporting_year="FY 2023-24 (Published Dec 2024)",
        factor_value=0.727,
        unit="kg CO2e/kWh",
        notes=(
            "All-India Weighted Average Grid Emission Factor including renewable energy "
            "(0.727 tCO2/MWh = 0.727 kg CO2e/kWh)."
        ),
        is_default=False,
    ),
    EmissionFactorSpec(
        version_code="CEA-v19.0-FY2022-23",
        source_name="Central Electricity Authority (CEA), Ministry of Power, Govt. of India — CO2 Baseline Database Version 19.0",
        reporting_year="FY 2022-23 (Published Dec 2023)",
        factor_value=0.716,
        unit="kg CO2e/kWh",
        notes=(
            "All-India Weighted Average Grid Emission Factor including renewable energy "
            "(0.716 tCO2/MWh = 0.716 kg CO2e/kWh)."
        ),
        is_default=False,
    ),
)

SUPPORTED_FACTOR_UNITS = ("kg CO2e/kWh", "kg CO2/kWh")
MAX_PLAUSIBLE_KG_PER_KWH = 2.5


def validate_emission_factor_payload(
    version_code: str,
    source_name: str,
    reporting_year: str,
    factor_value: float,
    unit: str = "kg CO2e/kWh",
) -> dict[str, Any]:
    """Validate an emission factor configuration before storing or using it."""
    clean_version = (version_code or "").strip()
    clean_source = (source_name or "").strip()
    clean_year = (reporting_year or "").strip()
    clean_unit = (unit or "kg CO2e/kWh").strip()

    if len(clean_version) < 3:
        raise ValueError("Emission factor version code must be at least 3 characters.")
    if len(clean_source) < 5:
        raise ValueError("Authoritative emission factor source must be specified.")
    if len(clean_year) < 4:
        raise ValueError("Reporting year for the emission factor must be specified.")
    if clean_unit not in SUPPORTED_FACTOR_UNITS:
        raise ValueError(
            f"Unsupported emission factor unit '{clean_unit}'. Use one of: {', '.join(SUPPORTED_FACTOR_UNITS)}."
        )

    try:
        numeric_value = float(factor_value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Emission factor value must be a valid number.") from exc

    if numeric_value <= 0:
        raise ValueError("Emission factor value must be greater than zero.")
    if numeric_value > MAX_PLAUSIBLE_KG_PER_KWH:
        raise ValueError(
            f"Emission factor {numeric_value} exceeds {MAX_PLAUSIBLE_KG_PER_KWH} kg CO2e/kWh. "
            "Check units (1 tCO2/MWh = 1 kg CO2e/kWh; do not enter g CO2/kWh)."
        )

    return {
        "version_code": clean_version,
        "source_name": clean_source,
        "reporting_year": clean_year,
        "factor_value": round(numeric_value, 4),
        "unit": clean_unit,
    }


def get_default_factor_spec() -> EmissionFactorSpec:
    """Return the default authoritative CEA grid emission factor specification."""
    for spec in AUTHORITATIVE_CEA_FACTORS:
        if spec.is_default:
            return spec
    return AUTHORITATIVE_CEA_FACTORS[0]
