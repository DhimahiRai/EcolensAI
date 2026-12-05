"""Shared UI styling, navigation state, and context helpers for EcoLens AI."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

import streamlit as st

from core.database import (
    DEFAULT_DB_PATH,
    get_active_emission_factor,
    get_electricity_records,
    get_esg_responses,
    get_organization,
    init_db,
)
from core.esg_engine import evaluate_esg_completeness

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STYLES_PATH = PROJECT_ROOT / "assets" / "styles.css"

NAV_ITEMS: list[tuple[str, str, str]] = [
    ("Dashboard", "📊", "dashboard"),
    ("Organization Profile", "🏢", "organization"),
    ("Electricity Data", "⚡", "electricity_data"),
    ("Bill Upload", "🧾", "bill_upload"),
    ("Carbon Calculator", "🌿", "carbon_calculator"),
    ("AI Analytics", "🤖", "ai_analytics"),
    ("ESG Gap Analyzer", "📋", "esg_analyzer"),
    ("Scenario Simulator", "🎯", "scenario_simulator"),
    ("Reports", "📄", "reports"),
    ("Settings", "⚙️", "settings"),
]


def load_custom_css() -> None:
    """Inject the custom forest-green and emerald CSS stylesheet."""
    if STYLES_PATH.exists():
        css = STYLES_PATH.read_text(encoding="utf-8")
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def render_page_header(title: str, subtitle: str) -> None:
    """Render a consistent top header card for each EcoLens AI module."""
    st.markdown(
        f"""
        <div class="eco-page-header">
            <div class="eco-page-title">{html.escape(title)}</div>
            <div class="eco-page-subtitle">{html.escape(subtitle)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(
    label: str,
    value: str,
    caption: str,
    badge_text: str | None = None,
    badge_kind: str = "estimate",
) -> None:
    """Render a styled sustainability KPI card."""
    badge_html = ""
    if badge_text:
        cls = "eco-badge-estimate"
        if badge_kind == "demo":
            cls = "eco-badge-demo"
        elif badge_kind == "live":
            cls = "eco-badge-live"
        badge_html = f'<div class="eco-badge {cls}">{html.escape(badge_text)}</div>'

    st.markdown(
        f"""
        <div class="eco-kpi-card">
            <div class="eco-kpi-label">{html.escape(label)}</div>
            <div class="eco-kpi-value">{html.escape(value)}</div>
            <div class="eco-kpi-caption">{html.escape(caption)}</div>
            {badge_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_demo_banner_if_needed(is_demo: bool) -> None:
    """Display a clear warning banner whenever Demonstration Mode is active."""
    if is_demo:
        st.markdown(
            """
            <div class="eco-demo-banner">
                <strong>DEMONSTRATION DATA MODE ACTIVE:</strong> You are viewing isolated sample data
                for <em>Sahyadri Precision Components Pvt. Ltd.</em> Live organization records remain
                completely separate and untouched. Switch back to <strong>Live Organization</strong>
                anytime from the sidebar.
            </div>
            """,
            unsafe_allow_html=True,
        )


def build_app_context(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, Any]:
    """Initialize DB and assemble current workspace state for the active page."""
    init_db(db_path)
    if "demo_mode" not in st.session_state:
        st.session_state["demo_mode"] = False
    is_demo = bool(st.session_state["demo_mode"])

    org = get_organization(is_demo=is_demo, db_path=db_path)
    active_factor = get_active_emission_factor(db_path=db_path)

    if org is not None:
        org_id = int(org["id"])
        records_df = get_electricity_records(org_id=org_id, db_path=db_path)
        esg_saved = get_esg_responses(org_id=org_id, db_path=db_path)
        esg_eval = evaluate_esg_completeness(esg_saved)
    else:
        import pandas as pd

        records_df = pd.DataFrame()
        esg_saved = {}
        esg_eval = evaluate_esg_completeness({})

    return {
        "db_path": db_path,
        "is_demo": is_demo,
        "org": org,
        "active_factor": active_factor,
        "records_df": records_df,
        "esg_saved": esg_saved,
        "esg_eval": esg_eval,
    }


def require_organization(ctx: dict[str, Any]) -> bool:
    """Guide the user cleanly when no organization profile has been created yet."""
    if ctx["org"] is not None:
        return True

    st.info(
        "No organization profile exists yet in **Live Organization** mode. "
        "Create your organization profile first, or switch to **Demonstration Data** in the sidebar "
        "to explore a 15-month Indian sample dataset."
    )
    if st.button("Go to Organization Profile", type="primary"):
        st.session_state["active_page"] = "organization"
        st.rerun()
    return False
