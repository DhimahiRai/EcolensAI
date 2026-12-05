"""Tests for AI trend analysis, anomaly detection, forecasting, and recommendations."""

import pandas as pd

from core.analytics import run_full_analytics
from core.recommendations import generate_personalized_recommendations
from core.sample_data import DEMO_MONTHLY_RECORDS


def test_analytics_with_insufficient_data() -> None:
    small_df = pd.DataFrame(
        [
            {"year": 2026, "month": 1, "kwh": 1000.0, "co2_emissions_kg": 675.0, "bill_amount_inr": 8000.0},
            {"year": 2026, "month": 2, "kwh": 1100.0, "co2_emissions_kg": 742.5, "bill_amount_inr": 8800.0},
        ]
    )
    res = run_full_analytics(small_df, active_factor_value=0.675)
    assert res["trend"]["available"] is False
    assert res["anomalies"]["available"] is False
    assert res["forecast"]["available"] is False
    assert res["forecast"]["forecasts"] == []
    assert any("At least 4" in line or "4 months" in line for line in [res["forecast"]["message"]])


def test_analytics_and_anomaly_detection_on_demo_dataset() -> None:
    df = pd.DataFrame(
        [
            {
                "year": r["year"],
                "month": r["month"],
                "kwh": r["kwh"],
                "co2_emissions_kg": round(r["kwh"] * 0.675, 2),
                "bill_amount_inr": r["bill_amount_inr"],
            }
            for r in DEMO_MONTHLY_RECORDS
        ]
    )
    res = run_full_analytics(df, active_factor_value=0.675)
    assert res["trend"]["available"] is True
    assert res["anomalies"]["available"] is True

    flagged_periods = [a.period_label for a in res["anomalies"]["anomalies"]]
    assert "May 2026" in flagged_periods
    may_flag = [a for a in res["anomalies"]["anomalies"] if a.period_label == "May 2026"][0]
    assert "above historical" in may_flag.reason

    assert res["forecast"]["available"] is True
    assert len(res["forecast"]["forecasts"]) == 3
    assert all(pt.is_estimate for pt in res["forecast"]["forecasts"])

    recs = generate_personalized_recommendations(
        df,
        res,
        {"industry": "Small Manufacturing & Light Engineering"},
    )
    assert len(recs) >= 2
    assert any("May 2026" in r.title for r in recs)
