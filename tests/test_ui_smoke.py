"""Streamlit UI smoke tests verifying all 10 navigation pages render cleanly."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_app_boots_and_navigates_all_pages(tmp_path: Path, monkeypatch) -> None:
    # Isolate database used by app.py during test run
    test_db = tmp_path / "ui_smoke.db"
    import core.database as db_mod
    import core.ui_helpers as ui_mod
    import app as app_mod

    monkeypatch.setattr(db_mod, "DEFAULT_DB_PATH", test_db)
    monkeypatch.setattr(ui_mod, "DEFAULT_DB_PATH", test_db)
    monkeypatch.setattr(app_mod, "DEFAULT_DB_PATH", test_db)

    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=20)
    at.run()
    assert not at.exception

    # Click "Load & View Demo Dataset" in sidebar to populate demo org & navigate
    demo_btns = [b for b in at.sidebar.button if "Demo Dataset" in b.label]
    assert demo_btns, "Expected Load & View Demo Dataset button in sidebar"
    demo_btns[0].click()
    at.run()
    assert not at.exception

    # Navigate across every single page key in NAV_ITEMS in Demo Mode
    for _, _, key in ui_mod.NAV_ITEMS:
        nav_btns = [b for b in at.sidebar.button if b.key == f"nav_{key}"]
        assert nav_btns, f"Missing sidebar nav button for {key}"
        nav_btns[0].click()
        at.run()
        assert not at.exception, f"Page '{key}' raised an exception: {at.exception}"


def test_live_org_and_report_buttons(tmp_path: Path, monkeypatch) -> None:
    test_db = tmp_path / "ui_live.db"
    import core.database as db_mod
    import core.ui_helpers as ui_mod
    import app as app_mod

    monkeypatch.setattr(db_mod, "DEFAULT_DB_PATH", test_db)
    monkeypatch.setattr(ui_mod, "DEFAULT_DB_PATH", test_db)
    monkeypatch.setattr(app_mod, "DEFAULT_DB_PATH", test_db)

    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=20)
    at.run()
    assert not at.exception

    # Go to Organization Profile and create a live org
    [b for b in at.sidebar.button if b.key == "nav_organization"][0].click()
    at.run()
    assert not at.exception

    at.text_input[0].set_value("Kaveri Office Collective")
    at.text_input[1].set_value("Mysuru")
    [b for b in at.button if "Register Organization Profile" in b.label][0].click()
    at.run()
    assert not at.exception
    assert db_mod.get_organization(is_demo=False, db_path=test_db) is not None

    # Navigate to Reports and trigger PDF & CSV generation
    [b for b in at.sidebar.button if b.key == "nav_reports"][0].click()
    at.run()
    assert not at.exception

    [b for b in at.button if "Build PDF Sustainability Report" in b.label][0].click()
    at.run()
    assert not at.exception
    assert at.session_state["ready_pdf_bytes"].startswith(b"%PDF-")

    [b for b in at.button if "Prepare CSV Electricity Export" in b.label][0].click()
    at.run()
    assert not at.exception
    assert b"Electricity_Consumption_kWh" in at.session_state["ready_csv_bytes"]
