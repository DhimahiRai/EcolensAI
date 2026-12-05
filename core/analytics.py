"""Explainable AI and statistical analytics for monthly electricity consumption."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LinearRegression, Ridge

from core.calculations import calculate_co2_emissions, format_period_label

MIN_MONTHS_FOR_TREND = 3
MIN_MONTHS_FOR_ANOMALY = 4
MIN_MONTHS_FOR_FORECAST = 4


@dataclass(frozen=True)
class AnomalyFlag:
    """Detected anomalous consumption period with transparent statistical reasoning."""

    year: int
    month: int
    period_label: str
    kwh: float
    co2_emissions_kg: float
    z_score: float
    pct_above_baseline: float
    isolation_flagged: bool
    reason: str


@dataclass(frozen=True)
class ForecastPoint:
    """Estimated future monthly consumption and Scope 2 emissions."""

    year: int
    month: int
    period_label: str
    predicted_kwh: float
    lower_kwh: float
    upper_kwh: float
    predicted_co2_kg: float
    is_estimate: bool = True


def _prepare_chronological_df(records_df: pd.DataFrame) -> pd.DataFrame:
    if records_df is None or records_df.empty:
        return pd.DataFrame()
    df = records_df.copy()
    df["year"] = pd.to_numeric(df["year"], errors="coerce").astype(int)
    df["month"] = pd.to_numeric(df["month"], errors="coerce").astype(int)
    df["kwh"] = pd.to_numeric(df["kwh"], errors="coerce").fillna(0.0)
    df["co2_emissions_kg"] = pd.to_numeric(df["co2_emissions_kg"], errors="coerce").fillna(0.0)
    df = df.sort_values(["year", "month"]).reset_index(drop=True)
    df["period_label"] = [
        format_period_label(int(r.year), int(r.month)) for r in df.itertuples(index=False)
    ]
    return df


def analyze_consumption_trends(df: pd.DataFrame) -> dict[str, Any]:
    """Perform linear regression trend analysis and month-over-month comparisons."""
    n = len(df)
    if n == 0:
        return {
            "available": False,
            "message": "No electricity consumption records available for trend analysis.",
            "direction": "insufficient_data",
            "slope_kwh_per_month": 0.0,
            "r2_score": None,
            "overall_change_pct": None,
            "mom_changes": [],
            "summer_avg_kwh": None,
            "non_summer_avg_kwh": None,
        }

    mom_changes: list[dict[str, Any]] = []
    for idx in range(1, n):
        prev_kwh = float(df.loc[idx - 1, "kwh"])
        curr_kwh = float(df.loc[idx, "kwh"])
        delta_kwh = round(curr_kwh - prev_kwh, 2)
        delta_pct = round((delta_kwh / prev_kwh) * 100.0, 1) if prev_kwh > 0 else None
        mom_changes.append(
            {
                "period": str(df.loc[idx, "period_label"]),
                "prev_period": str(df.loc[idx - 1, "period_label"]),
                "delta_kwh": delta_kwh,
                "delta_pct": delta_pct,
            }
        )

    summer_mask = df["month"].isin([3, 4, 5, 6])
    summer_avg = round(float(df.loc[summer_mask, "kwh"].mean()), 2) if summer_mask.any() else None
    non_summer_avg = (
        round(float(df.loc[~summer_mask, "kwh"].mean()), 2) if (~summer_mask).any() else None
    )

    if n < MIN_MONTHS_FOR_TREND:
        return {
            "available": False,
            "message": (
                f"At least {MIN_MONTHS_FOR_TREND} months of data are needed for regression trend analysis "
                f"(currently {n} month(s) recorded)."
            ),
            "direction": "insufficient_data",
            "slope_kwh_per_month": 0.0,
            "r2_score": None,
            "overall_change_pct": None,
            "mom_changes": mom_changes,
            "summer_avg_kwh": summer_avg,
            "non_summer_avg_kwh": non_summer_avg,
        }

    x = np.arange(n, dtype=float).reshape(-1, 1)
    y = df["kwh"].to_numpy(dtype=float)

    model = LinearRegression()
    model.fit(x, y)
    slope = float(model.coef_[0])
    r2 = float(model.score(x, y)) if np.std(y) > 0 else 1.0
    mean_kwh = float(np.mean(y))
    rel_slope_pct = (slope / mean_kwh) * 100.0 if mean_kwh > 0 else 0.0

    first_pred = float(model.predict(np.array([[0.0]]))[0])
    last_pred = float(model.predict(np.array([[float(n - 1)]]))[0])
    overall_change_pct = (
        round(((last_pred - first_pred) / abs(first_pred)) * 100.0, 1)
        if abs(first_pred) > 1e-6
        else 0.0
    )

    if rel_slope_pct >= 1.2:
        direction = "increasing"
    elif rel_slope_pct <= -1.2:
        direction = "decreasing"
    else:
        direction = "stable"

    return {
        "available": True,
        "message": (
            f"Consumption trend is {direction} at {slope:+,.1f} kWh/month "
            f"({rel_slope_pct:+.1f}% of monthly mean per month, R² = {r2:.2f})."
        ),
        "direction": direction,
        "slope_kwh_per_month": round(slope, 2),
        "relative_slope_pct": round(rel_slope_pct, 2),
        "r2_score": round(r2, 3),
        "overall_change_pct": overall_change_pct,
        "mean_kwh": round(mean_kwh, 2),
        "std_kwh": round(float(np.std(y, ddof=1)), 2) if n > 1 else 0.0,
        "cv_pct": round((float(np.std(y, ddof=1)) / mean_kwh) * 100.0, 1) if mean_kwh > 0 and n > 1 else 0.0,
        "mom_changes": mom_changes,
        "summer_avg_kwh": summer_avg,
        "non_summer_avg_kwh": non_summer_avg,
    }


def detect_anomalies(df: pd.DataFrame) -> dict[str, Any]:
    """Detect unusually high electricity consumption using Z-score/MAD and Isolation Forest."""
    n = len(df)
    if n < MIN_MONTHS_FOR_ANOMALY:
        return {
            "available": False,
            "message": (
                f"At least {MIN_MONTHS_FOR_ANOMALY} monthly records are needed for statistical "
                f"anomaly detection (currently {n} month(s) recorded)."
            ),
            "anomalies": [],
        }

    y = df["kwh"].to_numpy(dtype=float)
    mean_val = float(np.mean(y))
    std_val = float(np.std(y, ddof=1))
    median_val = float(np.median(y))
    mad = float(np.median(np.abs(y - median_val)))

    iso_flags = np.ones(n, dtype=int)
    if n >= 6 and std_val > 0:
        features = np.column_stack(
            [
                y,
                np.sin(2 * np.pi * df["month"].to_numpy(dtype=float) / 12.0),
                np.cos(2 * np.pi * df["month"].to_numpy(dtype=float) / 12.0),
            ]
        )
        iso = IsolationForest(contamination=min(0.18, max(0.08, 1.5 / n)), random_state=42)
        iso_flags = iso.fit_predict(features)

    anomalies: list[AnomalyFlag] = []
    for idx, row in enumerate(df.itertuples(index=False)):
        kwh = float(row.kwh)
        # Compute leave-one-out baseline so a single extreme spike does not mask itself
        others = np.delete(y, idx)
        baseline_mean = float(np.mean(others)) if len(others) > 0 else mean_val
        baseline_std = float(np.std(others, ddof=1)) if len(others) > 1 else std_val

        z_score = (kwh - baseline_mean) / baseline_std if baseline_std > 1e-6 else 0.0
        mod_z = (0.6745 * (kwh - median_val) / mad) if mad > 1e-6 else 0.0
        pct_above = ((kwh - baseline_mean) / baseline_mean) * 100.0 if baseline_mean > 0 else 0.0
        iso_flagged = bool(iso_flags[idx] == -1 and kwh > baseline_mean)

        is_high_spike = (
            (z_score >= 1.75 and pct_above >= 15.0)
            or (mod_z >= 2.2 and pct_above >= 18.0)
            or (iso_flagged and pct_above >= 15.0)
        )
        if is_high_spike:
            reasons: list[str] = [
                f"{pct_above:.1f}% above historical leave-one-out average ({baseline_mean:,.0f} kWh)"
            ]
            if z_score >= 1.75:
                reasons.append(f"Z-score = {z_score:.2f} (> 1.75 threshold)")
            if mod_z >= 2.2:
                reasons.append(f"robust MAD Z-score = {mod_z:.2f}")
            if iso_flagged:
                reasons.append("flagged as high-consumption outlier by Isolation Forest")

            anomalies.append(
                AnomalyFlag(
                    year=int(row.year),
                    month=int(row.month),
                    period_label=str(row.period_label),
                    kwh=round(kwh, 2),
                    co2_emissions_kg=round(float(row.co2_emissions_kg), 2),
                    z_score=round(z_score, 2),
                    pct_above_baseline=round(pct_above, 1),
                    isolation_flagged=iso_flagged,
                    reason="; ".join(reasons) + ".",
                )
            )

    return {
        "available": True,
        "message": (
            f"Detected {len(anomalies)} high-consumption anomaly month(s)."
            if anomalies
            else "No abnormal high-consumption spikes detected against historical patterns."
        ),
        "anomalies": anomalies,
    }


def forecast_consumption(
    df: pd.DataFrame,
    emission_factor_kg_per_kwh: float,
    horizon_months: int = 3,
) -> dict[str, Any]:
    """Forecast upcoming monthly electricity demand and Scope 2 CO2 emissions."""
    n = len(df)
    if n < MIN_MONTHS_FOR_FORECAST:
        return {
            "available": False,
            "model_used": None,
            "message": (
                f"Insufficient historical data for predictive modeling: at least "
                f"{MIN_MONTHS_FOR_FORECAST} months are required (currently {n} month(s)). "
                "Estimates are withheld to avoid misleading projections."
            ),
            "forecasts": [],
        }

    t = np.arange(n, dtype=float)
    months = df["month"].to_numpy(dtype=float)
    y = df["kwh"].to_numpy(dtype=float)

    use_seasonal = n >= 8
    if use_seasonal:
        X = np.column_stack(
            [t, np.sin(2 * np.pi * months / 12.0), np.cos(2 * np.pi * months / 12.0)]
        )
        model = Ridge(alpha=1.5)
        model_label = "Seasonal Ridge Regression (trend + annual Fourier seasonality)"
    else:
        X = t.reshape(-1, 1)
        model = Ridge(alpha=1.0)
        model_label = "Regularized Linear Trend (Ridge Regression)"

    model.fit(X, y)
    fitted = model.predict(X)
    residuals = y - fitted
    rmse = float(np.sqrt(np.mean(residuals ** 2))) if n > 2 else float(np.std(y))

    last_year = int(df.iloc[-1]["year"])
    last_month = int(df.iloc[-1]["month"])

    forecasts: list[ForecastPoint] = []
    cur_y, cur_m = last_year, last_month
    for step in range(1, horizon_months + 1):
        cur_m += 1
        if cur_m > 12:
            cur_m = 1
            cur_y += 1
        future_t = float(n - 1 + step)
        if use_seasonal:
            X_fut = np.array(
                [[future_t, np.sin(2 * np.pi * cur_m / 12.0), np.cos(2 * np.pi * cur_m / 12.0)]]
            )
        else:
            X_fut = np.array([[future_t]])

        pred_kwh = max(0.0, float(model.predict(X_fut)[0]))
        margin = 1.28 * rmse  # ~80% interval
        lower_kwh = max(0.0, pred_kwh - margin)
        upper_kwh = pred_kwh + margin
        pred_co2 = calculate_co2_emissions(pred_kwh, emission_factor_kg_per_kwh)

        forecasts.append(
            ForecastPoint(
                year=cur_y,
                month=cur_m,
                period_label=format_period_label(cur_y, cur_m),
                predicted_kwh=round(pred_kwh, 1),
                lower_kwh=round(lower_kwh, 1),
                upper_kwh=round(upper_kwh, 1),
                predicted_co2_kg=round(pred_co2, 1),
                is_estimate=True,
            )
        )

    return {
        "available": True,
        "model_used": model_label,
        "rmse_kwh": round(rmse, 1),
        "message": (
            f"Generated {horizon_months}-month estimated forecast using {model_label} "
            f"(historical RMSE ≈ {rmse:,.0f} kWh). Predictions are estimates, not metered measurements."
        ),
        "forecasts": forecasts,
    }


def generate_natural_language_insights(
    df: pd.DataFrame,
    trend: dict[str, Any],
    anomaly_result: dict[str, Any],
    forecast_result: dict[str, Any],
) -> list[str]:
    """Generate transparent, data-grounded natural-language insights."""
    if df.empty:
        return [
            "No electricity records are currently available. Add monthly consumption records or upload electricity bills to unlock AI-assisted insights."
        ]

    insights: list[str] = []
    n = len(df)
    total_kwh = float(df["kwh"].sum())
    total_co2 = float(df["co2_emissions_kg"].sum())
    avg_kwh = total_kwh / n
    peak_row = df.loc[df["kwh"].idxmax()]
    low_row = df.loc[df["kwh"].idxmin()]

    insights.append(
        f"Across {n} recorded month(s), total electricity consumption is {total_kwh:,.1f} kWh, "
        f"resulting in an estimated {total_co2:,.1f} kg CO2e ({total_co2 / 1000.0:,.2f} tCO2e) "
        f"at an average of {avg_kwh:,.1f} kWh/month."
    )

    if n >= 2:
        spread_pct = (
            ((float(peak_row["kwh"]) - float(low_row["kwh"])) / float(low_row["kwh"])) * 100.0
            if float(low_row["kwh"]) > 0
            else 0.0
        )
        insights.append(
            f"Peak consumption occurred in {peak_row['period_label']} ({float(peak_row['kwh']):,.1f} kWh), "
            f"which is {spread_pct:,.1f}% higher than the lowest month in {low_row['period_label']} "
            f"({float(low_row['kwh']):,.1f} kWh)."
        )

    if trend.get("available"):
        direction = trend["direction"]
        slope = trend["slope_kwh_per_month"]
        if direction == "increasing":
            insights.append(
                f"Linear regression shows an upward trend of +{slope:,.1f} kWh/month "
                f"(approx. {trend['overall_change_pct']:+.1f}% over the observed span), "
                "suggesting rising baseline demand or seasonal cooling load."
            )
        elif direction == "decreasing":
            insights.append(
                f"Linear regression shows a downward trend of {slope:,.1f} kWh/month "
                f"({trend['overall_change_pct']:+.1f}% over the observed span), indicating improving energy discipline."
            )
        else:
            insights.append(
                f"Monthly electricity usage is relatively stable around {trend['mean_kwh']:,.0f} kWh/month "
                f"(coefficient of variation: {trend['cv_pct']:.1f}%)."
            )

        if trend.get("summer_avg_kwh") and trend.get("non_summer_avg_kwh"):
            diff_pct = (
                (trend["summer_avg_kwh"] - trend["non_summer_avg_kwh"])
                / trend["non_summer_avg_kwh"]
            ) * 100.0
            if diff_pct >= 12.0:
                insights.append(
                    f"Summer months (Mar–Jun) average {trend['summer_avg_kwh']:,.0f} kWh compared to "
                    f"{trend['non_summer_avg_kwh']:,.0f} kWh in other months (+{diff_pct:.1f}%), "
                    "highlighting cooling/HVAC sensitivity."
                )
    else:
        insights.append(trend["message"])

    anomalies: list[AnomalyFlag] = anomaly_result.get("anomalies", [])
    if anomaly_result.get("available"):
        if anomalies:
            flagged_names = ", ".join(a.period_label for a in anomalies)
            insights.append(
                f"Anomaly detection flagged {flagged_names} for unusually high consumption. "
                f"Primary driver: {anomalies[0].reason}"
            )
        else:
            insights.append("No anomalous consumption spikes were detected relative to historical variance.")
    else:
        insights.append(anomaly_result["message"])

    if forecast_result.get("available") and forecast_result.get("forecasts"):
        next_pt: ForecastPoint = forecast_result["forecasts"][0]
        total_proj_kwh = sum(f.predicted_kwh for f in forecast_result["forecasts"])
        total_proj_co2 = sum(f.predicted_co2_kg for f in forecast_result["forecasts"])
        insights.append(
            f"Estimated next-month demand ({next_pt.period_label}) is {next_pt.predicted_kwh:,.0f} kWh "
            f"(~{next_pt.predicted_co2_kg:,.0f} kg CO2e), with a 3-month projected total of "
            f"{total_proj_kwh:,.0f} kWh (~{total_proj_co2:,.0f} kg CO2e)."
        )

    return insights


def run_full_analytics(
    records_df: pd.DataFrame,
    active_factor_value: float,
    horizon_months: int = 3,
) -> dict[str, Any]:
    """Run trend, anomaly, predictive forecast, and natural-language insight pipeline."""
    df = _prepare_chronological_df(records_df)
    trend = analyze_consumption_trends(df)
    anomalies = detect_anomalies(df)
    forecast = forecast_consumption(
        df,
        emission_factor_kg_per_kwh=active_factor_value,
        horizon_months=horizon_months,
    )
    insights = generate_natural_language_insights(df, trend, anomalies, forecast)

    return {
        "df": df,
        "record_count": len(df),
        "trend": trend,
        "anomalies": anomalies,
        "forecast": forecast,
        "insights": insights,
    }
