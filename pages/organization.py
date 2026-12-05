"""Organization profile registration and update page."""

from __future__ import annotations

from typing import Any

import streamlit as st

from core.database import upsert_organization
from core.ui_helpers import render_page_header

INDIAN_STATES_AND_UTS = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh",
    "Delhi (NCT)", "Goa", "Gujarat", "Haryana", "Himachal Pradesh",
    "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram",
    "Nagaland", "Odisha", "Puducherry", "Punjab", "Rajasthan", "Sikkim",
    "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal", "Chandigarh", "Other / UT",
]

INDUSTRY_TYPES = [
    "IT & Software Services Office",
    "Small Manufacturing & Light Engineering",
    "Retail & Commercial Establishment",
    "Educational Institution / Campus",
    "Healthcare Clinic / Diagnostic Center",
    "Hospitality & Food Services",
    "Logistics & Warehousing",
    "Co-working / Professional Services",
    "Other Small Organization",
]


def render(ctx: dict[str, Any]) -> None:
    render_page_header(
        "Organization Profile",
        "Register or update your small organization's primary office/facility details in India.",
    )

    org = ctx["org"]
    db_path = ctx["db_path"]
    is_demo = ctx["is_demo"]

    if org is not None:
        st.success(
            f"Active profile loaded: **{org['name']}** ({org['city']}, {org['state']}) — "
            f"Reporting Year **{org['reporting_year']}**."
        )
    else:
        st.info("Fill in the form below to register your organization profile.")

    default_name = org["name"] if org else ""
    default_industry = org["industry"] if org else INDUSTRY_TYPES[0]
    default_city = org["city"] if org else ""
    default_state = org["state"] if org else "Karnataka"
    default_email = org.get("contact_email", "") if org else ""
    default_phone = org.get("contact_phone", "") if org else ""
    default_year = int(org["reporting_year"]) if org else 2026

    industry_choices = list(INDUSTRY_TYPES)
    if default_industry and default_industry not in industry_choices:
        industry_choices.insert(0, default_industry)

    state_choices = list(INDIAN_STATES_AND_UTS)
    if default_state and default_state not in state_choices:
        state_choices.insert(0, default_state)

    with st.form("org_profile_form", clear_on_submit=False):
        col1, col2 = st.columns(2)
        with col1:
            name = st.text_input("Organization Name *", value=default_name, placeholder="e.g., GreenGrid Studio Pvt. Ltd.")
            industry = st.selectbox(
                "Industry / Organization Type *",
                options=industry_choices,
                index=industry_choices.index(default_industry),
            )
            city = st.text_input("City *", value=default_city, placeholder="e.g., Bengaluru")
        with col2:
            state = st.selectbox(
                "State / UT (India) *",
                options=state_choices,
                index=state_choices.index(default_state),
            )
            reporting_year = st.number_input(
                "Primary Reporting Year *",
                min_value=2000,
                max_value=2100,
                value=default_year,
                step=1,
            )
            contact_email = st.text_input("Contact Email (Optional)", value=default_email, placeholder="ops@example.in")
            contact_phone = st.text_input("Contact Phone (Optional)", value=default_phone, placeholder="+91-...")

        submit_label = "Update Organization Profile" if org else "Register Organization Profile"
        submitted = st.form_submit_button(submit_label, type="primary")

    if submitted:
        try:
            saved = upsert_organization(
                name=name,
                industry=industry,
                city=city,
                state=state,
                reporting_year=int(reporting_year),
                contact_email=contact_email,
                contact_phone=contact_phone,
                is_demo=is_demo,
                db_path=db_path,
            )
            st.success(f"Saved organization profile for **{saved['name']}**.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))

    if org:
        st.caption(f"Profile created: `{org['created_at']}` · Last updated: `{org['updated_at']}`")
