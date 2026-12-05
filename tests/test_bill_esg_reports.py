"""Tests for bill extraction/parsing, ESG scoring, PDF report generation, and CSV exports."""

import io
from pathlib import Path

import pandas as pd
import pytest
from PIL import Image
from reportlab.pdfgen import canvas

from core.analytics import run_full_analytics
from core.bill_extractor import extract_bill_data, parse_bill_text
from core.calculations import build_standard_scenarios
from core.database import get_active_emission_factor, get_electricity_records, init_db
from core.esg_engine import evaluate_esg_completeness
from core.recommendations import generate_personalized_recommendations
from core.report_generator import generate_csv_export, generate_pdf_report
from core.sample_data import load_demonstration_dataset


def _make_sample_bill_pdf_bytes() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 760, "BESCOM ELECTRICITY BILL")
    c.drawString(72, 740, "Consumer No: CA99887766")
    c.drawString(72, 720, "Billing Month: April 2026")
    c.drawString(72, 700, "Units Consumed: 2,450 kWh")
    c.drawString(72, 680, "Total Amount Payable: Rs. 22,150.50")
    c.save()
    return buf.getvalue()


def test_bill_parsing_and_pdf_extraction() -> None:
    pdf_bytes = _make_sample_bill_pdf_bytes()
    result = extract_bill_data("bescom_apr_2026.pdf", pdf_bytes)
    assert result.extraction_status == "extracted"
    assert result.extracted_month == 4
    assert result.extracted_year == 2026
    assert result.extracted_kwh == pytest.approx(2450.0)
    assert result.extracted_amount_inr == pytest.approx(22150.50)
    assert result.utility_provider == "BESCOM"
    assert result.consumer_number == "CA99887766"


def test_bill_rejects_unsupported_and_corrupt_files() -> None:
    with pytest.raises(ValueError, match="Unsupported file type"):
        extract_bill_data("bill.docx", b"not-supported")

    with pytest.raises(ValueError, match="empty"):
        extract_bill_data("empty.pdf", b"")

    with pytest.raises(ValueError, match="Unreadable or corrupted"):
        extract_bill_data("broken.png", b"not-an-image")

    # Valid blank PNG should never crash; returns graceful result for manual confirmation
    img_buf = io.BytesIO()
    Image.new("RGB", (200, 100), color="white").save(img_buf, format="PNG")
    blank_res = extract_bill_data("blank.png", img_buf.getvalue())
    assert blank_res.extraction_status in ("needs_manual_entry", "partial", "extracted")


def test_parse_bill_text_numeric_date_fallback() -> None:
    parsed = parse_bill_text("MSEDCL Bill Date: 12-08-2026 | Billed Units: 890 kWh | INR 7,840")
    assert parsed["extracted_month"] == 8
    assert parsed["extracted_year"] == 2026
    assert parsed["extracted_kwh"] == pytest.approx(890.0)
    assert parsed["extracted_amount_inr"] == pytest.approx(7840.0)


def test_esg_completeness_scoring() -> None:
    responses = {
        "electricity_records": {"status": "Available"},
        "monthly_tracking": {"status": "Available"},
        "renewable_nonrenewable_split": {"status": "Not applicable"},
        "scope2_ghg_emissions": {"status": "Partially available"},
        "calculation_methodology": {"status": "Missing"},
    }
    res = evaluate_esg_completeness(responses)
    # 9 applicable items (10 total - 1 Not applicable); points = 1 + 1 + 0.5 = 2.5
    assert res["applicable_count"] == 9
    assert res["earned_points"] == pytest.approx(2.5)
    assert res["completeness_pct"] == pytest.approx(27.8, abs=0.1)
    assert "official BRSR certification" in res["disclaimer"]
    assert "does not constitute" in res["disclaimer"]


def test_pdf_and_csv_report_generation(tmp_path: Path) -> None:
    db_path = tmp_path / "reports.db"
    init_db(db_path)
    org = load_demonstration_dataset(reset_existing=True, db_path=db_path)
    df = get_electricity_records(int(org["id"]), db_path=db_path)
    factor = get_active_emission_factor(db_path)
    analytics = run_full_analytics(df, active_factor_value=float(factor["factor_value"]))
    recs = generate_personalized_recommendations(df, analytics, org)
    scenarios = build_standard_scenarios(float(df["kwh"].sum()), float(factor["factor_value"]), custom_pct=15.0)
    esg = evaluate_esg_completeness({"electricity_records": {"status": "Available"}})

    pdf_bytes = generate_pdf_report(
        org_profile=org,
        reporting_period_label="Oct 2025 – Dec 2026",
        records_df=df,
        active_factor=factor,
        analytics_result=analytics,
        esg_evaluation=esg,
        scenarios=scenarios,
        recommendations=recs,
        is_demo=True,
    )
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 5000

    csv_bytes = generate_csv_export(df)
    csv_text = csv_bytes.decode("utf-8")
    assert "Electricity_Consumption_kWh" in csv_text
    assert "Estimated_CO2_Emissions_kg_CO2e" in csv_text
    assert "CEA-v22.0-FY2025-26" in csv_text

    # Empty records edge case should still build cleanly
    empty_pdf = generate_pdf_report(
        org_profile=org,
        reporting_period_label="2026",
        records_df=pd.DataFrame(),
        active_factor=factor,
        analytics_result=run_full_analytics(pd.DataFrame(), 0.675),
        esg_evaluation=esg,
        scenarios=[],
        recommendations=[],
        is_demo=False,
    )
    assert empty_pdf.startswith(b"%PDF-")
