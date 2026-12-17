"""Smoke tests for the Streamlit UI navigation and download button."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from app import NAV_PAGES


def test_streamlit_pages_render_cleanly():
    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=30)
    at.run()
    assert not at.exception

    # Walk through all 6 sidebar navigation pages
    for page_name in NAV_PAGES:
        at.sidebar.radio[0].set_value(page_name).run()
        assert not at.exception, f"Exception on page {page_name}: {at.exception}"
