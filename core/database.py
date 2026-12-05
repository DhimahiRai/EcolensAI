"""SQLite persistence layer for EcoLens AI with strict live/demo isolation and factor versioning."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from core.calculations import (
    DuplicatePeriodError,
    calculate_co2_emissions,
    validate_consumption_input,
    validate_month_year,
)
from core.emission_factors import (
    AUTHORITATIVE_CEA_FACTORS,
    validate_emission_factor_payload,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "ecolens.db"

VALID_ESG_STATUSES = (
    "Available",
    "Partially available",
    "Missing",
    "Not applicable",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def get_connection(db_path: Path | str = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Yield an initialized SQLite connection with foreign keys enabled."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str = DEFAULT_DB_PATH) -> Path:
    """Create database tables if absent and seed authoritative CEA emission factors."""
    path = Path(db_path)
    with get_connection(path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS organizations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                industry TEXT NOT NULL,
                city TEXT NOT NULL,
                state TEXT NOT NULL,
                contact_email TEXT DEFAULT '',
                contact_phone TEXT DEFAULT '',
                reporting_year INTEGER NOT NULL,
                is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1)),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS emission_factors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                version_code TEXT NOT NULL UNIQUE,
                source_name TEXT NOT NULL,
                reporting_year TEXT NOT NULL,
                factor_value REAL NOT NULL CHECK (factor_value > 0),
                unit TEXT NOT NULL DEFAULT 'kg CO2e/kWh',
                notes TEXT DEFAULT '',
                is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
                is_active INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1)),
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS uploaded_bills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                organization_id INTEGER NOT NULL,
                filename TEXT NOT NULL,
                file_type TEXT NOT NULL,
                file_size_bytes INTEGER NOT NULL DEFAULT 0,
                extraction_method TEXT NOT NULL,
                extraction_status TEXT NOT NULL,
                raw_text TEXT DEFAULT '',
                extracted_month INTEGER,
                extracted_year INTEGER,
                extracted_kwh REAL,
                extracted_amount_inr REAL,
                consumer_number TEXT DEFAULT '',
                utility_provider TEXT DEFAULT '',
                confidence_note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS electricity_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                organization_id INTEGER NOT NULL,
                year INTEGER NOT NULL,
                month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
                kwh REAL NOT NULL CHECK (kwh >= 0),
                bill_amount_inr REAL CHECK (bill_amount_inr IS NULL OR bill_amount_inr >= 0),
                notes TEXT DEFAULT '',
                source_type TEXT NOT NULL DEFAULT 'manual' CHECK (source_type IN ('manual', 'bill_upload', 'demo_seed')),
                bill_id INTEGER,
                emission_factor_id INTEGER NOT NULL,
                emission_factor_version TEXT NOT NULL,
                emission_factor_value REAL NOT NULL CHECK (emission_factor_value > 0),
                co2_emissions_kg REAL NOT NULL CHECK (co2_emissions_kg >= 0),
                measurement_type TEXT NOT NULL DEFAULT 'estimated_grid',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (organization_id, year, month),
                FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE,
                FOREIGN KEY (bill_id) REFERENCES uploaded_bills(id) ON DELETE SET NULL,
                FOREIGN KEY (emission_factor_id) REFERENCES emission_factors(id) ON DELETE RESTRICT
            );

            CREATE TABLE IF NOT EXISTS esg_responses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                organization_id INTEGER NOT NULL,
                item_key TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('Available', 'Partially available', 'Missing', 'Not applicable')),
                evidence_notes TEXT DEFAULT '',
                updated_at TEXT NOT NULL,
                UNIQUE (organization_id, item_key),
                FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS scenario_simulations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                organization_id INTEGER NOT NULL,
                scenario_name TEXT NOT NULL,
                base_year INTEGER,
                base_kwh REAL NOT NULL CHECK (base_kwh >= 0),
                reduction_pct REAL NOT NULL CHECK (reduction_pct >= 0 AND reduction_pct <= 100),
                new_kwh REAL NOT NULL CHECK (new_kwh >= 0),
                kwh_saved REAL NOT NULL CHECK (kwh_saved >= 0),
                emission_factor_version TEXT NOT NULL,
                emission_factor_value REAL NOT NULL CHECK (emission_factor_value > 0),
                original_co2_kg REAL NOT NULL CHECK (original_co2_kg >= 0),
                new_co2_kg REAL NOT NULL CHECK (new_co2_kg >= 0),
                co2_avoided_kg REAL NOT NULL CHECK (co2_avoided_kg >= 0),
                created_at TEXT NOT NULL,
                FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS generated_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                organization_id INTEGER NOT NULL,
                report_type TEXT NOT NULL CHECK (report_type IN ('PDF', 'CSV')),
                reporting_year INTEGER,
                filename TEXT NOT NULL,
                summary_notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE
            );
            """
        )

        # Ensure only one live organization and one demo organization exist per primary scope
        existing_factors = conn.execute("SELECT COUNT(*) FROM emission_factors").fetchone()[0]
        now = _utc_now_iso()
        if existing_factors == 0:
            for spec in AUTHORITATIVE_CEA_FACTORS:
                conn.execute(
                    """
                    INSERT INTO emission_factors (
                        version_code, source_name, reporting_year, factor_value,
                        unit, notes, is_default, is_active, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        spec.version_code,
                        spec.source_name,
                        spec.reporting_year,
                        spec.factor_value,
                        spec.unit,
                        spec.notes,
                        1 if spec.is_default else 0,
                        1 if spec.is_default else 0,
                        now,
                    ),
                )
        else:
            active_count = conn.execute(
                "SELECT COUNT(*) FROM emission_factors WHERE is_active = 1"
            ).fetchone()[0]
            if active_count == 0:
                conn.execute(
                    "UPDATE emission_factors SET is_active = 1 WHERE id = (SELECT id FROM emission_factors ORDER BY is_default DESC, id ASC LIMIT 1)"
                )
    return path


# ---------------------------------------------------------------------------
# Organization Profile
# ---------------------------------------------------------------------------

def get_organization(
    is_demo: bool = False,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any] | None:
    """Return the primary organization profile for either live or demonstration mode."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM organizations
            WHERE is_demo = ?
            ORDER BY id ASC
            LIMIT 1
            """,
            (1 if is_demo else 0,),
        ).fetchone()
    return dict(row) if row else None


def upsert_organization(
    name: str,
    industry: str,
    city: str,
    state: str,
    reporting_year: int,
    contact_email: str = "",
    contact_phone: str = "",
    is_demo: bool = False,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Create or update the organization profile with input validation."""
    clean_name = (name or "").strip()
    clean_industry = (industry or "").strip()
    clean_city = (city or "").strip()
    clean_state = (state or "").strip()
    clean_email = (contact_email or "").strip()
    clean_phone = (contact_phone or "").strip()

    if len(clean_name) < 2:
        raise ValueError("Organization name must be at least 2 characters.")
    if len(clean_industry) < 2:
        raise ValueError("Industry/organization type must be specified.")
    if len(clean_city) < 2:
        raise ValueError("City must be specified.")
    if len(clean_state) < 2:
        raise ValueError("State must be specified.")

    _, valid_year = validate_month_year(1, reporting_year)
    now = _utc_now_iso()
    demo_flag = 1 if is_demo else 0

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM organizations WHERE is_demo = ? ORDER BY id ASC LIMIT 1",
            (demo_flag,),
        ).fetchone()
        if existing:
            org_id = int(existing["id"])
            conn.execute(
                """
                UPDATE organizations
                SET name = ?, industry = ?, city = ?, state = ?,
                    contact_email = ?, contact_phone = ?, reporting_year = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    clean_name,
                    clean_industry,
                    clean_city,
                    clean_state,
                    clean_email,
                    clean_phone,
                    valid_year,
                    now,
                    org_id,
                ),
            )
        else:
            cursor = conn.execute(
                """
                INSERT INTO organizations (
                    name, industry, city, state, contact_email, contact_phone,
                    reporting_year, is_demo, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_name,
                    clean_industry,
                    clean_city,
                    clean_state,
                    clean_email,
                    clean_phone,
                    valid_year,
                    demo_flag,
                    now,
                    now,
                ),
            )
            org_id = int(cursor.lastrowid)

        row = conn.execute("SELECT * FROM organizations WHERE id = ?", (org_id,)).fetchone()
    return dict(row)


# ---------------------------------------------------------------------------
# Emission Factors
# ---------------------------------------------------------------------------

def list_emission_factors(db_path: Path | str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return all configured emission factor versions ordered by active/default status."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM emission_factors
            ORDER BY is_active DESC, is_default DESC, id ASC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def get_active_emission_factor(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Return the currently active Indian grid emission factor configuration."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM emission_factors WHERE is_active = 1 ORDER BY id ASC LIMIT 1"
        ).fetchone()
        if row is None:
            row = conn.execute(
                "SELECT * FROM emission_factors ORDER BY is_default DESC, id ASC LIMIT 1"
            ).fetchone()
        if row is None:
            raise RuntimeError("No emission factors configured in database.")
    return dict(row)


def get_emission_factor_by_id(
    factor_id: int,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any] | None:
    """Fetch a single emission factor row by primary key."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM emission_factors WHERE id = ?", (int(factor_id),)
        ).fetchone()
    return dict(row) if row else None


def add_emission_factor(
    version_code: str,
    source_name: str,
    reporting_year: str,
    factor_value: float,
    unit: str = "kg CO2e/kWh",
    notes: str = "",
    make_active: bool = False,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Validate and insert a new emission factor version without overwriting historical ones."""
    validated = validate_emission_factor_payload(
        version_code=version_code,
        source_name=source_name,
        reporting_year=reporting_year,
        factor_value=factor_value,
        unit=unit,
    )
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        dup = conn.execute(
            "SELECT id FROM emission_factors WHERE LOWER(version_code) = LOWER(?)",
            (validated["version_code"],),
        ).fetchone()
        if dup:
            raise ValueError(
                f"Emission factor version '{validated['version_code']}' already exists."
            )

        if make_active:
            conn.execute("UPDATE emission_factors SET is_active = 0")

        cursor = conn.execute(
            """
            INSERT INTO emission_factors (
                version_code, source_name, reporting_year, factor_value,
                unit, notes, is_default, is_active, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                validated["version_code"],
                validated["source_name"],
                validated["reporting_year"],
                validated["factor_value"],
                validated["unit"],
                (notes or "").strip(),
                1 if make_active else 0,
                now,
            ),
        )
        new_id = int(cursor.lastrowid)
        row = conn.execute("SELECT * FROM emission_factors WHERE id = ?", (new_id,)).fetchone()
    return dict(row)


def set_active_emission_factor(
    factor_id: int,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Activate a configured emission factor version for future calculations."""
    with get_connection(db_path) as conn:
        target = conn.execute(
            "SELECT * FROM emission_factors WHERE id = ?", (int(factor_id),)
        ).fetchone()
        if target is None:
            raise ValueError(f"Emission factor id {factor_id} was not found.")
        conn.execute("UPDATE emission_factors SET is_active = 0")
        conn.execute(
            "UPDATE emission_factors SET is_active = 1 WHERE id = ?", (int(factor_id),)
        )
        updated = conn.execute(
            "SELECT * FROM emission_factors WHERE id = ?", (int(factor_id),)
        ).fetchone()
    return dict(updated)


# ---------------------------------------------------------------------------
# Electricity Records
# ---------------------------------------------------------------------------

def _resolve_factor(
    conn: sqlite3.Connection,
    factor_id: int | None = None,
) -> sqlite3.Row:
    if factor_id is not None:
        row = conn.execute(
            "SELECT * FROM emission_factors WHERE id = ?", (int(factor_id),)
        ).fetchone()
        if row is None:
            raise ValueError(f"Emission factor id {factor_id} not found.")
        return row
    row = conn.execute(
        "SELECT * FROM emission_factors WHERE is_active = 1 ORDER BY id ASC LIMIT 1"
    ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT * FROM emission_factors ORDER BY is_default DESC, id ASC LIMIT 1"
        ).fetchone()
    if row is None:
        raise RuntimeError("No emission factors configured in database.")
    return row


def add_electricity_record(
    org_id: int,
    month: int,
    year: int,
    kwh: float,
    bill_amount_inr: float | None = None,
    notes: str = "",
    source_type: str = "manual",
    bill_id: int | None = None,
    factor_id: int | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Validate and insert a monthly electricity record, preventing duplicate periods."""
    clean = validate_consumption_input(
        month=month,
        year=year,
        kwh=kwh,
        bill_amount_inr=bill_amount_inr,
        notes=notes,
    )
    if source_type not in ("manual", "bill_upload", "demo_seed"):
        raise ValueError(f"Invalid source_type '{source_type}'.")

    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        dup = conn.execute(
            """
            SELECT id FROM electricity_records
            WHERE organization_id = ? AND year = ? AND month = ?
            """,
            (int(org_id), clean["year"], clean["month"]),
        ).fetchone()
        if dup:
            raise DuplicatePeriodError(
                f"A record for {clean['month']:02d}/{clean['year']} already exists "
                "(edit the existing record if you want to update it)."
            )

        factor = _resolve_factor(conn, factor_id)
        factor_val = float(factor["factor_value"])
        co2_kg = calculate_co2_emissions(clean["kwh"], factor_val)

        cursor = conn.execute(
            """
            INSERT INTO electricity_records (
                organization_id, year, month, kwh, bill_amount_inr, notes,
                source_type, bill_id, emission_factor_id, emission_factor_version,
                emission_factor_value, co2_emissions_kg, measurement_type,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'estimated_grid', ?, ?)
            """,
            (
                int(org_id),
                clean["year"],
                clean["month"],
                clean["kwh"],
                clean["bill_amount_inr"],
                clean["notes"],
                source_type,
                bill_id,
                int(factor["id"]),
                str(factor["version_code"]),
                factor_val,
                co2_kg,
                now,
                now,
            ),
        )
        new_id = int(cursor.lastrowid)
        row = conn.execute(
            "SELECT * FROM electricity_records WHERE id = ?", (new_id,)
        ).fetchone()
    return dict(row)


def update_electricity_record(
    record_id: int,
    org_id: int,
    month: int,
    year: int,
    kwh: float,
    bill_amount_inr: float | None = None,
    notes: str = "",
    factor_id: int | None = None,
    recalculate_with_active: bool = False,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Update an existing electricity record and automatically recalculate CO2 emissions."""
    clean = validate_consumption_input(
        month=month,
        year=year,
        kwh=kwh,
        bill_amount_inr=bill_amount_inr,
        notes=notes,
    )
    now = _utc_now_iso()

    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM electricity_records WHERE id = ? AND organization_id = ?",
            (int(record_id), int(org_id)),
        ).fetchone()
        if existing is None:
            raise ValueError("Selected electricity record was not found for this organization.")

        collision = conn.execute(
            """
            SELECT id FROM electricity_records
            WHERE organization_id = ? AND year = ? AND month = ? AND id != ?
            """,
            (int(org_id), clean["year"], clean["month"], int(record_id)),
        ).fetchone()
        if collision:
            raise DuplicatePeriodError(
                f"Another record already exists for {clean['month']:02d}/{clean['year']}."
            )

        if factor_id is not None:
            factor = _resolve_factor(conn, factor_id)
        elif recalculate_with_active:
            factor = _resolve_factor(conn, None)
        else:
            factor = _resolve_factor(conn, int(existing["emission_factor_id"]))

        factor_val = float(factor["factor_value"])
        co2_kg = calculate_co2_emissions(clean["kwh"], factor_val)

        conn.execute(
            """
            UPDATE electricity_records
            SET year = ?, month = ?, kwh = ?, bill_amount_inr = ?, notes = ?,
                emission_factor_id = ?, emission_factor_version = ?,
                emission_factor_value = ?, co2_emissions_kg = ?, updated_at = ?
            WHERE id = ? AND organization_id = ?
            """,
            (
                clean["year"],
                clean["month"],
                clean["kwh"],
                clean["bill_amount_inr"],
                clean["notes"],
                int(factor["id"]),
                str(factor["version_code"]),
                factor_val,
                co2_kg,
                now,
                int(record_id),
                int(org_id),
            ),
        )
        updated = conn.execute(
            "SELECT * FROM electricity_records WHERE id = ?", (int(record_id),)
        ).fetchone()
    return dict(updated)


def delete_electricity_record(
    record_id: int,
    org_id: int,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> bool:
    """Delete a monthly electricity record owned by the given organization."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM electricity_records WHERE id = ? AND organization_id = ?",
            (int(record_id), int(org_id)),
        )
        return cur.rowcount > 0


def get_electricity_records(
    org_id: int,
    year: int | None = None,
    month: int | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> pd.DataFrame:
    """Return electricity consumption records sorted chronologically as a DataFrame."""
    query = """
        SELECT r.*, ef.source_name AS factor_source_name, ef.reporting_year AS factor_reporting_year,
               ef.unit AS factor_unit
        FROM electricity_records r
        JOIN emission_factors ef ON ef.id = r.emission_factor_id
        WHERE r.organization_id = ?
    """
    params: list[Any] = [int(org_id)]
    if year is not None:
        query += " AND r.year = ?"
        params.append(int(year))
    if month is not None:
        query += " AND r.month = ?"
        params.append(int(month))
    query += " ORDER BY r.year ASC, r.month ASC"

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()

    if not rows:
        return pd.DataFrame(
            columns=[
                "id",
                "organization_id",
                "year",
                "month",
                "kwh",
                "bill_amount_inr",
                "notes",
                "source_type",
                "bill_id",
                "emission_factor_id",
                "emission_factor_version",
                "emission_factor_value",
                "co2_emissions_kg",
                "measurement_type",
                "created_at",
                "updated_at",
                "factor_source_name",
                "factor_reporting_year",
                "factor_unit",
            ]
        )

    df = pd.DataFrame([dict(r) for r in rows])
    df["period_date"] = pd.to_datetime(
        df["year"].astype(str) + "-" + df["month"].astype(str).str.zfill(2) + "-01"
    )
    df["period_label"] = df["period_date"].dt.strftime("%b %Y")
    return df


def recalculate_org_records_with_factor(
    org_id: int,
    factor_id: int,
    year: int | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> int:
    """Explicitly recalculate stored records using a chosen emission factor version."""
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        factor = _resolve_factor(conn, factor_id)
        factor_val = float(factor["factor_value"])
        query = "SELECT id, kwh FROM electricity_records WHERE organization_id = ?"
        params: list[Any] = [int(org_id)]
        if year is not None:
            query += " AND year = ?"
            params.append(int(year))
        rows = conn.execute(query, params).fetchall()

        for r in rows:
            new_co2 = calculate_co2_emissions(float(r["kwh"]), factor_val)
            conn.execute(
                """
                UPDATE electricity_records
                SET emission_factor_id = ?, emission_factor_version = ?,
                    emission_factor_value = ?, co2_emissions_kg = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    int(factor["id"]),
                    str(factor["version_code"]),
                    factor_val,
                    new_co2,
                    now,
                    int(r["id"]),
                ),
            )
    return len(rows)


# ---------------------------------------------------------------------------
# Uploaded Bills
# ---------------------------------------------------------------------------

def save_uploaded_bill(
    org_id: int,
    filename: str,
    file_type: str,
    file_size_bytes: int,
    extraction_method: str,
    extraction_status: str,
    raw_text: str = "",
    extracted_month: int | None = None,
    extracted_year: int | None = None,
    extracted_kwh: float | None = None,
    extracted_amount_inr: float | None = None,
    consumer_number: str = "",
    utility_provider: str = "",
    confidence_note: str = "",
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Persist metadata and extracted preview values for an uploaded electricity bill."""
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO uploaded_bills (
                organization_id, filename, file_type, file_size_bytes,
                extraction_method, extraction_status, raw_text,
                extracted_month, extracted_year, extracted_kwh, extracted_amount_inr,
                consumer_number, utility_provider, confidence_note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(org_id),
                filename,
                file_type,
                int(file_size_bytes),
                extraction_method,
                extraction_status,
                (raw_text or "")[:15000],
                extracted_month,
                extracted_year,
                extracted_kwh,
                extracted_amount_inr,
                (consumer_number or "")[:120],
                (utility_provider or "")[:120],
                (confidence_note or "")[:500],
                now,
            ),
        )
        new_id = int(cursor.lastrowid)
        row = conn.execute("SELECT * FROM uploaded_bills WHERE id = ?", (new_id,)).fetchone()
    return dict(row)


def list_uploaded_bills(
    org_id: int,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Return uploaded bill audit logs for an organization."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM uploaded_bills
            WHERE organization_id = ?
            ORDER BY id DESC
            """,
            (int(org_id),),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# ESG Checklist
# ---------------------------------------------------------------------------

def get_esg_responses(
    org_id: int,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, dict[str, Any]]:
    """Return saved ESG checklist responses keyed by item_key."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM esg_responses WHERE organization_id = ?", (int(org_id),)
        ).fetchall()
    return {str(r["item_key"]): dict(r) for r in rows}


def upsert_esg_response(
    org_id: int,
    item_key: str,
    status: str,
    evidence_notes: str = "",
    db_path: Path | str = DEFAULT_DB_PATH,
) -> None:
    """Save or update a single ESG checklist response."""
    if status not in VALID_ESG_STATUSES:
        raise ValueError(f"Invalid ESG status '{status}'.")
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO esg_responses (organization_id, item_key, status, evidence_notes, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (organization_id, item_key) DO UPDATE SET
                status = excluded.status,
                evidence_notes = excluded.evidence_notes,
                updated_at = excluded.updated_at
            """,
            (int(org_id), item_key, status, (evidence_notes or "").strip(), now),
        )


def upsert_esg_responses_bulk(
    org_id: int,
    responses: dict[str, dict[str, str]],
    db_path: Path | str = DEFAULT_DB_PATH,
) -> None:
    """Save or update multiple ESG checklist items in one transaction."""
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        for item_key, payload in responses.items():
            status = payload["status"]
            if status not in VALID_ESG_STATUSES:
                raise ValueError(f"Invalid ESG status '{status}' for '{item_key}'.")
            notes = (payload.get("evidence_notes") or "").strip()
            conn.execute(
                """
                INSERT INTO esg_responses (organization_id, item_key, status, evidence_notes, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (organization_id, item_key) DO UPDATE SET
                    status = excluded.status,
                    evidence_notes = excluded.evidence_notes,
                    updated_at = excluded.updated_at
                """,
                (int(org_id), item_key, status, notes, now),
            )


# ---------------------------------------------------------------------------
# Scenarios & Report Logs
# ---------------------------------------------------------------------------

def save_scenario_simulation(
    org_id: int,
    scenario_name: str,
    base_year: int | None,
    base_kwh: float,
    reduction_pct: float,
    new_kwh: float,
    kwh_saved: float,
    emission_factor_version: str,
    emission_factor_value: float,
    original_co2_kg: float,
    new_co2_kg: float,
    co2_avoided_kg: float,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Persist a what-if electricity reduction simulation snapshot."""
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO scenario_simulations (
                organization_id, scenario_name, base_year, base_kwh, reduction_pct,
                new_kwh, kwh_saved, emission_factor_version, emission_factor_value,
                original_co2_kg, new_co2_kg, co2_avoided_kg, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(org_id),
                scenario_name.strip(),
                base_year,
                float(base_kwh),
                float(reduction_pct),
                float(new_kwh),
                float(kwh_saved),
                emission_factor_version,
                float(emission_factor_value),
                float(original_co2_kg),
                float(new_co2_kg),
                float(co2_avoided_kg),
                now,
            ),
        )
        new_id = int(cursor.lastrowid)
        row = conn.execute(
            "SELECT * FROM scenario_simulations WHERE id = ?", (new_id,)
        ).fetchone()
    return dict(row)


def list_scenario_simulations(
    org_id: int,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Return saved what-if scenario simulations for an organization."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM scenario_simulations
            WHERE organization_id = ?
            ORDER BY id DESC
            """,
            (int(org_id),),
        ).fetchall()
    return [dict(r) for r in rows]


def log_generated_report(
    org_id: int,
    report_type: str,
    reporting_year: int | None,
    filename: str,
    summary_notes: str = "",
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Record a generated PDF or CSV sustainability report in report history."""
    if report_type not in ("PDF", "CSV"):
        raise ValueError("report_type must be 'PDF' or 'CSV'.")
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO generated_reports (
                organization_id, report_type, reporting_year, filename, summary_notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (int(org_id), report_type, reporting_year, filename, summary_notes, now),
        )
        new_id = int(cursor.lastrowid)
        row = conn.execute(
            "SELECT * FROM generated_reports WHERE id = ?", (new_id,)
        ).fetchone()
    return dict(row)


def list_generated_reports(
    org_id: int,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, Any]]:
    """Return history of generated reports for an organization."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM generated_reports
            WHERE organization_id = ?
            ORDER BY id DESC
            """,
            (int(org_id),),
        ).fetchall()
    return [dict(r) for r in rows]


def get_recent_activity(
    org_id: int,
    limit: int = 8,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict[str, str]]:
    """Aggregate recent data entries, bill uploads, simulations, and reports."""
    events: list[dict[str, str]] = []
    with get_connection(db_path) as conn:
        rec_rows = conn.execute(
            """
            SELECT year, month, kwh, source_type, updated_at
            FROM electricity_records
            WHERE organization_id = ?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (int(org_id), int(limit)),
        ).fetchall()
        for r in rec_rows:
            events.append(
                {
                    "timestamp": str(r["updated_at"]),
                    "category": "Electricity Data",
                    "description": (
                        f"Recorded {float(r['kwh']):,.1f} kWh for "
                        f"{int(r['month']):02d}/{int(r['year'])} ({r['source_type']})"
                    ),
                }
            )

        bill_rows = conn.execute(
            """
            SELECT filename, extraction_status, created_at
            FROM uploaded_bills
            WHERE organization_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (int(org_id), int(limit)),
        ).fetchall()
        for b in bill_rows:
            events.append(
                {
                    "timestamp": str(b["created_at"]),
                    "category": "Bill Upload",
                    "description": f"Processed {b['filename']} ({b['extraction_status']})",
                }
            )

        sim_rows = conn.execute(
            """
            SELECT scenario_name, co2_avoided_kg, created_at
            FROM scenario_simulations
            WHERE organization_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (int(org_id), int(limit)),
        ).fetchall()
        for s in sim_rows:
            events.append(
                {
                    "timestamp": str(s["created_at"]),
                    "category": "Scenario",
                    "description": (
                        f"Saved '{s['scenario_name']}' "
                        f"({float(s['co2_avoided_kg']):,.1f} kg CO2e avoided)"
                    ),
                }
            )

        rep_rows = conn.execute(
            """
            SELECT report_type, filename, created_at
            FROM generated_reports
            WHERE organization_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (int(org_id), int(limit)),
        ).fetchall()
        for p in rep_rows:
            events.append(
                {
                    "timestamp": str(p["created_at"]),
                    "category": "Report",
                    "description": f"Generated {p['report_type']} report: {p['filename']}",
                }
            )

    events.sort(key=lambda item: item["timestamp"], reverse=True)
    return events[:limit]


# ---------------------------------------------------------------------------
# Data Reset / Isolation Utilities
# ---------------------------------------------------------------------------

def clear_demo_data(db_path: Path | str = DEFAULT_DB_PATH) -> None:
    """Remove all demonstration-mode organizations and cascaded records."""
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM organizations WHERE is_demo = 1")


def clear_live_organization_data(db_path: Path | str = DEFAULT_DB_PATH) -> None:
    """Remove all live organization records without touching demonstration data."""
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM organizations WHERE is_demo = 0")
