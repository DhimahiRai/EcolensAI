"""BRSR-inspired electricity ESG reporting gap analyzer page."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from core.database import (
    VALID_ESG_STATUSES,
    list_generated_reports,
    list_scenario_simulations,
    upsert_esg_responses_bulk,
)
from core.esg_engine import (
    BRSR_DISCLAIMER,
    ESG_CHECKLIST_ITEMS,
    evaluate_esg_completeness,
    get_system_evidence_hints,
)
from core.ui_helpers import render_kpi_card, render_page_header, require_organization


def render(ctx: dict[str, Any]) -> None:
    render_page_header(
        "ESG Reporting Gap Analyzer",
        "BRSR-inspired internal electricity disclosure readiness check and gap remediation tracker.",
    )

    st.warning(BRSR_DISCLAIMER)

    if not require_organization(ctx):
        return

    org = ctx["org"]
    org_id = int(org["id"])
    db_path = ctx["db_path"]
    esg_saved = ctx["esg_saved"]
    esg_eval = ctx["esg_eval"]

    # Score Summary Row
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(
            "Completeness Score",
            f"{esg_eval['completeness_pct']:.1f}%",
            f"{esg_eval['earned_points']:.1f} / {esg_eval['applicable_count']} applicable pts",
            badge_text="BRSR-Inspired Internal Check",
            badge_kind="live",
        )
    with k2:
        render_kpi_card("Available", str(esg_eval["available_count"]), "Fully documented disclosures")
    with k3:
        render_kpi_card("Partially Available", str(esg_eval["partial_count"]), "Needs completion / evidence")
    with k4:
        render_kpi_card(
            "Missing",
            str(esg_eval["missing_count"]),
            f"{esg_eval['not_applicable_count']} marked Not applicable",
        )

    st.progress(min(1.0, esg_eval["completeness_pct"] / 100.0))

    hints = get_system_evidence_hints(
        records_df=ctx["records_df"],
        active_factor=ctx["active_factor"],
        saved_scenarios=list_scenario_simulations(org_id, db_path=db_path),
        generated_reports=list_generated_reports(org_id, db_path=db_path),
    )

    tab_checklist, tab_gaps = st.tabs(["Interactive Disclosure Checklist", "Gaps & Recommended Actions"])

    with tab_checklist:
        with st.form("esg_checklist_form"):
            pending_updates: dict[str, dict[str, str]] = {}
            for idx, item in enumerate(ESG_CHECKLIST_ITEMS, start=1):
                saved_item = esg_saved.get(item.item_key, {})
                cur_status = saved_item.get("status", "Missing")
                if cur_status not in VALID_ESG_STATUSES:
                    cur_status = "Missing"
                cur_notes = saved_item.get("evidence_notes", "")

                st.markdown(f"**{idx}. {item.title}**")
                st.caption(f"{item.brsr_reference} — {item.description}")
                st.caption(f"💡 {hints.get(item.item_key, '')}")

                c1, c2 = st.columns([1.0, 2.0])
                with c1:
                    chosen_status = st.selectbox(
                        "Status",
                        options=list(VALID_ESG_STATUSES),
                        index=list(VALID_ESG_STATUSES).index(cur_status),
                        key=f"esg_status_{item.item_key}",
                        label_visibility="collapsed",
                    )
                with c2:
                    notes = st.text_input(
                        "Evidence / Internal Notes",
                        value=cur_notes,
                        placeholder="Add supporting evidence, file reference, or gap note...",
                        key=f"esg_notes_{item.item_key}",
                        label_visibility="collapsed",
                    )
                pending_updates[item.item_key] = {
                    "status": chosen_status,
                    "evidence_notes": notes,
                }
                st.markdown("<hr style='margin:0.5rem 0;border-color:#E5EFE8'>", unsafe_allow_html=True)

            save_btn = st.form_submit_button("Save ESG Assessment & Recalculate Score", type="primary")

        if save_btn:
            upsert_esg_responses_bulk(org_id=org_id, responses=pending_updates, db_path=db_path)
            updated_eval = evaluate_esg_completeness(
                {k: {"status": v["status"], "evidence_notes": v["evidence_notes"]} for k, v in pending_updates.items()}
            )
            st.success(
                f"Saved ESG assessment. Updated completeness score: **{updated_eval['completeness_pct']:.1f}%**."
            )
            st.rerun()

    with tab_gaps:
        st.subheader("Missing Disclosures")
        if esg_eval["missing_items"]:
            for m in esg_eval["missing_items"]:
                st.error(f"**{m['title']}** — {m['recommended_action']}")
        else:
            st.success("No items are currently marked Missing.")

        st.subheader("Partially Completed Disclosures")
        if esg_eval["partial_items"]:
            for p in esg_eval["partial_items"]:
                st.warning(f"**{p['title']}** — {p['recommended_action']}")
        else:
            st.info("No items are currently marked Partially available.")

        st.subheader("Prioritized Action Plan")
        if esg_eval["recommended_actions"]:
            actions_df = pd.DataFrame(esg_eval["recommended_actions"])[
                ["priority", "title", "action"]
            ]
            actions_df.columns = ["Priority", "Disclosure Item", "Recommended Closing Action"]
            st.dataframe(actions_df, use_container_width=True, hide_index=True)
        else:
            st.success("All applicable disclosure items are marked Available.")
