"""Streamlit 화면을 헤드리스로 실행하는 시나리오 테스트(AppTest)."""
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = str(ROOT / "app" / "streamlit_app.py")


@pytest.fixture(scope="module", autouse=True)
def samples():
    if not list((ROOT / "samples").glob("*.png")):
        subprocess.check_call([sys.executable, str(ROOT / "scripts" / "make_samples.py")])


def _run():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception, at.exception
    return at


def test_app_renders_with_default_algorithm():
    at = _run()
    assert len(at.tabs) == 5 and not at.error


def test_every_algorithm_selectable_without_error():
    at = _run()
    sel = next(s for s in at.sidebar.selectbox if s.key == "ip_algo")
    for i in range(len(sel.options)):
        sel.select_index(i).run()
        assert not at.exception, (i, at.exception)
        assert not at.error, (i, [e.value for e in at.error])
        sel = next(s for s in at.sidebar.selectbox if s.key == "ip_algo")


def test_save_history_and_duplicate_guard():
    at = _run()
    next(b for b in at.button if b.key == "ip_save").click().run()
    assert len(at.session_state["ip_history"]) == 1 and at.success
    next(b for b in at.button if b.key == "ip_save").click().run()
    assert len(at.session_state["ip_history"]) == 1 and at.warning


def test_empty_user_blocked():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.text_input[0].set_value("  ").run()
    assert at.sidebar.error and len(at.tabs) == 0
