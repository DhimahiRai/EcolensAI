# EcoLens AI — Electricity Carbon & ESG Analytics Platform

**EcoLens AI** is a 100% software-based Environmental Studies (EVS) web application built with **Python** and **Streamlit** for small organizations in **India** to monitor electricity consumption, estimate Scope 2 carbon emissions, identify BRSR-inspired reporting gaps, simulate reduction targets, and generate downloadable PDF and CSV sustainability reports.

---

## Core Capabilities

1. **Organization Profile** — Register and update a small organization's primary profile (organization name, industry/type, city, Indian state/UT, optional contact info, and reporting year).
2. **Manual Electricity Data Entry** — Log monthly electricity consumption (`kWh`), optional bill amounts (`INR`), and notes with validation, duplicate-period prevention, edit/delete controls, and automatic CO2 recalculation on edits.
3. **Electricity Bill Upload & Extraction** — Upload `PDF`, `JPG`, `JPEG`, or `PNG` electricity bills (`pdfplumber` + `pypdf` for digital PDFs; `pypdfium2` rendering + `pytesseract` when Tesseract is installed or macOS Vision OCR fallback on macOS). Extracted fields are always shown in an **editable confirmation form** before saving and are never silently committed.
4. **Carbon Footprint Calculator** — Computes location-based Scope 2 emissions (`kWh × Grid Emission Factor`) using authoritative Indian grid emission factors from the **Central Electricity Authority (CEA), Ministry of Power, Government of India** (*CO2 Baseline Database for the Indian Power Sector*):
   - `CEA-v22.0-FY2025-26`: `0.675 kg CO2e/kWh` (`0.675 tCO2/MWh`, All-India Weighted Average incl. RE, published Aug 2026) — default active factor
   - `CEA-v21.0-FY2024-25`: `0.710 kg CO2e/kWh` (`0.710 tCO2/MWh`, published Nov 2025)
   - `CEA-v20.0-FY2023-24`: `0.727 kg CO2e/kWh` (`0.727 tCO2/MWh`, published Dec 2024)
   - `CEA-v19.0-FY2022-23`: `0.716 kg CO2e/kWh` (`0.716 tCO2/MWh`, published Dec 2023)
   - Historical emission factor versions are preserved per record and new versions can be added in **Settings**. All emission values are explicitly labeled as **estimated** rather than independently audited measurements.
5. **AI-Powered Analytics** — Explainable Scikit-learn and statistical analytics:
   - Linear regression trend analysis & seasonal summer vs. non-summer comparisons
   - High-consumption anomaly detection (leave-one-out Z-score, robust MAD Z-score, and Isolation Forest with transparent explanations)
   - 3-month predictive demand & emissions estimates (Ridge / seasonal Fourier Ridge regression, withheld when fewer than 4 months are available)
   - Natural-language insights & pattern-driven electricity-saving recommendations
6. **ESG Reporting Gap Analyzer** — 10-point BRSR-inspired internal electricity disclosure assessment classifying each item as *Available*, *Partially available*, *Missing*, or *Not applicable*, with completeness scoring and gap-closing actions.
7. **What-If Scenario Simulator** — Compares 10%, 20%, 30%, and custom percentage reduction targets with Plotly visualizations and saved snapshot history.
8. **Interactive Dashboard & Downloadable Reports** — Real-time KPI cards, 4 interactive Plotly charts, year/month filtering, ReportLab PDF sustainability reports (with embedded Matplotlib charts), and UTF-8 CSV exports.
9. **Isolated Demonstration Data** — Includes a 15-month dataset (`Oct 2025 – Dec 2026`) for a fictional Indian organization (*Sahyadri Precision Components Pvt. Ltd.*) stored strictly separate (`is_demo = 1`) from live organization records (`is_demo = 0`).

---

## Project Structure

```text
EcolensAI/
├── app.py                      # Streamlit entrypoint & sidebar navigation
├── requirements.txt            # Python dependencies
├── pytest.ini                  # Pytest configuration
├── README.md
├── .streamlit/config.toml      # Light forest-green & emerald theme
├── assets/styles.css           # Custom UI styling & KPI cards
├── core/
│   ├── analytics.py            # Scikit-learn trends, anomaly detection & forecasting
│   ├── bill_extractor.py       # PDF extraction, OCR fallback & Indian bill parser
│   ├── calculations.py         # Carbon & what-if scenario math + input validation
│   ├── database.py             # SQLite schema, CRUD, duplicate protection & versioning
│   ├── emission_factors.py     # Authoritative CEA grid factors & validation
│   ├── esg_engine.py           # BRSR-inspired electricity ESG checklist & scorer
│   ├── recommendations.py      # Pattern-driven electricity-saving recommendations
│   ├── report_generator.py     # ReportLab PDF sustainability report & CSV export
│   ├── sample_data.py          # Isolated 15-month Indian demonstration dataset
│   └── ui_helpers.py           # Shared UI components & workspace context
├── pages/
│   ├── dashboard.py
│   ├── organization.py
│   ├── electricity_data.py
│   ├── bill_upload.py
│   ├── carbon_calculator.py
│   ├── ai_analytics.py
│   ├── esg_analyzer.py
│   ├── scenario_simulator.py
│   ├── reports.py
│   └── settings.py
├── data/
│   └── ecolens.db              # Auto-initialized SQLite database
└── tests/
    ├── test_analytics.py
    ├── test_bill_esg_reports.py
    ├── test_calculations.py
    ├── test_database.py
    └── test_ui_smoke.py
```

---

## Setup & Running Locally

### 1. Create a Virtual Environment & Install Dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Optional OCR Binary (`tesseract`)

- Digital PDF bills work out of the box via `pdfplumber` and `pypdf`.
- For scanned PDFs or `JPG`/`PNG` bill images, EcoLens AI uses **Tesseract OCR** (`pytesseract`) when `tesseract` is installed on your PATH, falls back to **macOS Vision OCR** on macOS when available, and always provides an editable confirmation form for manual entry or correction.
- To install Tesseract OCR on macOS: `brew install tesseract` (optional).

### 3. Run the Application

```bash
streamlit run app.py
```

### 4. Run Automated Tests

```bash
pytest -v
```
