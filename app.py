"""EcoLens AI — Streamlit Application Entrypoint."""

from __future__ import annotations

import streamlit as st

from core.database import DEFAULT_DB_PATH, get_organization, init_db
from core.sample_data import load_demonstration_dataset
from core.ui_helpers import (
    NAV_ITEMS,
    build_app_context,
    load_custom_css,
    render_demo_banner_if_needed,
)
from pages import (
    ai_analytics,
    bill_upload,
    carbon_calculator,
    dashboard,
    electricity_data,
    esg_analyzer,
    organization,
    reports,
    scenario_simulator,
    settings,
)

PAGE_RENDERERS = {
    "dashboard": dashboard.render,
    "organization": organization.render,
    "electricity_data": electricity_data.render,
    "bill_upload": bill_upload.render,
    "carbon_calculator": carbon_calculator.render,
    "ai_analytics": ai_analytics.render,
    "esg_analyzer": esg_analyzer.render,
    "scenario_simulator": scenario_simulator.render,
    "reports": reports.render,
    "settings": settings.render,
}


def main() -> None:
    st.set_page_config(
        page_title="EcoLens AI | Electricity Carbon & ESG Analytics",
        page_icon="🌿",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    init_db(DEFAULT_DB_PATH)
    load_custom_css()

    if "active_page" not in st.session_state:
        st.session_state["active_page"] = "dashboard"
    if "demo_mode" not in st.session_state:
        st.session_state["demo_mode"] = False

    with st.sidebar:
        st.markdown(
            """
            <div class="eco-brand-card">
                <div class="eco-brand-title">🌿 EcoLens AI</div>
                <div class="eco-brand-sub">Electricity Carbon &amp; ESG Platform · India</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Workspace Mode Switcher (Strict Live vs Demonstration Isolation)
        mode_labels = ["Live Organization", "Demonstration Data (Sample)"]
        current_idx = 1 if st.session_state["demo_mode"] else 0
        chosen_mode = st.radio(
            "Workspace Mode",
            options=mode_labels,
            index=current_idx,
            help=(
                "Live Organization keeps your actual records strictly separate from "
                "the 15-month fictional Indian demonstration dataset."
            ),
        )
        want_demo = chosen_mode == mode_labels[1]
        if want_demo != st.session_state["demo_mode"]:
            if want_demo and get_organization(is_demo=True, db_path=DEFAULT_DB_PATH) is None:
                load_demonstration_dataset(reset_existing=False, db_path=DEFAULT_DB_PATH)
            st.session_state["demo_mode"] = want_demo
            st.rerun()

        if not st.session_state["demo_mode"]:
            if st.button("Load & View Demo Dataset", use_container_width=True):
                load_demonstration_dataset(reset_existing=True, db_path=DEFAULT_DB_PATH)
                st.session_state["demo_mode"] = True
                st.session_state["active_page"] = "dashboard"
                st.rerun()

        st.markdown("---")
        st.caption("NAVIGATION")
        for label, icon, key in NAV_ITEMS:
            is_current = st.session_state["active_page"] == key
            btn_type = "primary" if is_current else "secondary"
            if st.button(
                f"{icon}  {label}",
                key=f"nav_{key}",
                use_container_width=True,
                type=btn_type,
            ):
                st.session_state["active_page"] = key
                st.rerun()

    ctx = build_app_context(DEFAULT_DB_PATH)

    with st.sidebar:
        st.markdown("---")
        org = ctx["org"]
        factor = ctx["active_factor"]
        if org:
            mode_tag = "DEMONSTRATION DATA" if ctx["is_demo"] else "LIVE WORKSPACE"
            st.caption(f"{mode_tag}")
            st.markdown(f"**{org['name']}**")
            st.caption(f"{org['city']}, {org['state']} · FY/Year {org['reporting_year']}")
        else:
            st.caption("LIVE WORKSPACE")
            st.caption("No organization registered yet.")

        st.caption(
            f"Grid Factor: `{factor['version_code']}` "
            f"({factor['factor_value']:.3f} {factor['unit']})"
        )

    render_demo_banner_if_needed(ctx["is_demo"])
    page_fn = PAGE_RENDERERS.get(st.session_state["active_page"], dashboard.render)
    page_fn(ctx)


if __name__ == "__main__":
    main()
