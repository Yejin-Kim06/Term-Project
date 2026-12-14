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


# ---------------------------------------------------------------- 경과 영상 비교 화면
def _followup():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=60).run()
    next(r for r in at.sidebar.radio if r.key == "demo_page").set_value("경과 영상 비교").run()
    assert not at.exception, at.exception
    return at


def test_followup_page_renders_and_shows_growth():
    at = _followup()
    assert len(at.tabs) == 5 and not at.error
    assert any("배" in m.delta for m in at.metric if m.delta)   # 면적 비율(배) 표시


def test_followup_every_align_and_algorithm_option_runs():
    at = _followup()
    for mode in ("resize", "translate", "none"):
        next(r for r in at.sidebar.radio if r.key == "fu_align").set_value(mode).run()
        assert not at.exception and not at.error, mode
    sel = next(s for s in at.sidebar.selectbox if s.key == "fu_algo")
    for i in range(len(sel.options)):
        sel.select_index(i).run()
        assert not at.exception and not at.error, i
        sel = next(s for s in at.sidebar.selectbox if s.key == "fu_algo")


def test_followup_save_duplicate_and_restore_previous_settings():
    at = _followup()
    sel = next(s for s in at.sidebar.selectbox if s.key == "fu_algo")
    sel.select("clahe").run()
    next(s for s in at.sidebar.slider if s.key == "fu_p_clahe_clip_limit").set_value(5.0).run()
    next(b for b in at.button if b.key == "fu_save").click().run()
    assert len(at.session_state["fu_history"]) == 1 and at.success
    next(b for b in at.button if b.key == "fu_save").click().run()
    assert len(at.session_state["fu_history"]) == 1 and at.warning
    # 설정을 바꾼 뒤 이전 기록에서 복원
    next(s for s in at.sidebar.selectbox if s.key == "fu_algo").select("(처리 없음)").run()
    next(b for b in at.button if b.key == "fu_prev_btn").click().run()
    assert not at.exception and not at.error
    assert at.session_state["fu_algo"] == "clahe"
    assert next(s for s in at.sidebar.slider if s.key == "fu_p_clahe_clip_limit").value == 5.0


def test_followup_failed_save_leaves_no_record(monkeypatch):
    # save_record 가 예외를 내면 기록이 남지 않아야 한다 (페이지 함수 직접 호출)
    from streamlit.testing.v1 import AppTest

    def script():
        import streamlit as st
        from app.followup_page import render_followup_page

        def boom(d):
            raise RuntimeError("db down")
        render_followup_page(user="u", save_record=boom)
    at = AppTest.from_function(script, default_timeout=60).run()
    next(b for b in at.button if b.key == "fu_save").click().run()
    assert at.error and len(at.session_state["fu_history"]) == 0
