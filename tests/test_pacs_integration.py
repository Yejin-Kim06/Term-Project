"""팀 DB(pacs_db)와의 연결 테스트 - 실제 PacsDB 를 메모리 저장소로 만들어 검증한다.

pacs_db 위치: 환경 변수 PACS_DB_PATH(= pacs_db 패키지가 들어 있는 폴더) 또는 저장소 루트의 pacs_db_project* 폴더.
찾지 못하면 이 파일의 테스트는 건너뛴다.
"""
import glob
import os
import pathlib
import sys

import cv2
import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _find_pacs_db():
    cands = [os.environ.get("PACS_DB_PATH", "")] + sorted(glob.glob(str(ROOT / "pacs_db_project*")))
    return next((c for c in cands if c and (pathlib.Path(c) / "pacs_db" / "__init__.py").exists()), None)


PATH = _find_pacs_db()
if PATH is None:
    pytest.skip("pacs_db 폴더를 찾을 수 없습니다 (PACS_DB_PATH 설정)", allow_module_level=True)
sys.path.append(PATH)   # append: 팀의 app.py 가 이 저장소의 app 패키지를 가리지 않게 한다

from pacs_db import (InvalidInput, InvalidTransition, LocalFileStore, MemoryStore, PacsDB,  # noqa: E402
                     PermissionDenied)

from app.pacs_adapter import (FOLLOWUP_ALGORITHM, make_followup_saver, make_processing_saver,  # noqa: E402
                              request_id_for, runs_to_records)
from imageproc.algorithms import apply_algorithm  # noqa: E402
from imageproc.followup import (compare_timepoints, make_followup_record, restore_settings,  # noqa: E402
                                build_followup_report)
from imageproc.report import make_record  # noqa: E402
from imageproc.roi import ROI  # noqa: E402
from imageproc.synthetic import FOLLOWUP_ROI, make_followup_pair  # noqa: E402

PNG = lambda a: cv2.imencode(".png", a)[1].tobytes()  # noqa: E731


@pytest.fixture
def env(tmp_path):
    store = MemoryStore()
    db = PacsDB(store, LocalFileStore(tmp_path / "files"))
    for uid, role in [("reg1", "registrar"), ("rev1", "reviewer"), ("rev2", "reviewer"), ("adm", "admin")]:
        store.set(f"users/{uid}", {"role": role, "email": f"{uid}@test.com", "name": uid})
    t0, t1 = make_followup_pair()
    db.create_case("reg1", "C-001", "CT", "2026-12-01", "모의")
    a = db.add_image("reg1", "C-001", "t0.png", PNG(t0))
    b = db.add_image("reg1", "C-001", "t1.png", PNG(t1))
    db.assign_case("adm", "C-001", "rev1")
    db.change_status("rev1", "C-001", "in_review")
    return db, a["id"], b["id"], t0, t1


def _proc_record(img, roi=ROI(*FOLLOWUP_ROI), key="clahe", params=None, notes=""):
    res = apply_algorithm(key, img, params)
    rec = make_record(img, res, image_sha256="s" * 64, image_filename="t0.png", created_by="rev1@test.com", roi=roi, case_id="C-001", notes=notes)
    return res, rec.to_firestore_dict()


def test_processing_record_saved_as_run_with_result_file(env):
    db, a, b, t0, _ = env
    res, rec = _proc_record(t0, params={"clip_limit": 3.0})
    run = make_processing_saver(db, "rev1", "C-001", a)(rec, result_png=PNG(res.image))
    runs = db.list_runs("rev1", "C-001", a)
    assert len(runs) == 1 and runs[0]["algorithm"] == "clahe" and runs[0]["params"]["clip_limit"] == 3.0
    assert runs[0]["roi"] == dict(zip("xywh", FOLLOWUP_ROI))
    assert runs[0]["features"]["stats_after"]["mean"] == pytest.approx(rec["stats_after"]["mean"])
    assert runs[0]["run_by"] == "rev1" and db.read_result("rev1", "C-001", run["id"])[:4] == b"\x89PNG"


def test_same_content_saved_twice_is_one_record(env):
    db, a, _, t0, _ = env
    res, rec = _proc_record(t0)
    save = make_processing_saver(db, "rev1", "C-001", a)
    first, second = save(rec, PNG(res.image)), save(rec, PNG(res.image))
    assert first["duplicate"] is False and second["duplicate"] is True and len(db.list_runs("rev1", "C-001")) == 1
    _, rec2 = _proc_record(t0, notes="메모 변경")
    assert save(rec2, None)["duplicate"] is False and len(db.list_runs("rev1", "C-001")) == 2


def test_request_id_is_valid_for_pacs_rules():
    import re
    assert re.match(r"^[A-Za-z0-9_-]{8,64}$", request_id_for("a", {"x": 1}, None))
    assert request_id_for("a", 1) == request_id_for("a", 1) != request_id_for("a", 2)


@pytest.mark.parametrize("uid,exc", [("reg1", PermissionDenied), ("rev2", PermissionDenied), ("adm", PermissionDenied)])
def test_only_assigned_reviewer_can_save(env, uid, exc):
    db, a, _, t0, _ = env
    _, rec = _proc_record(t0)
    with pytest.raises(exc):
        make_processing_saver(db, uid, "C-001", a)(rec, None)
    assert db.list_runs("adm", "C-001") == []


def test_cannot_save_after_review_done(env):
    db, a, _, t0, _ = env
    db.add_note("rev1", "C-001", "리포트", kind="report")
    db.change_status("rev1", "C-001", "done")
    _, rec = _proc_record(t0)
    with pytest.raises(InvalidTransition):
        make_processing_saver(db, "rev1", "C-001", a)(rec, None)


def test_roi_outside_image_rejected_by_db(env):
    db, a, _, t0, _ = env
    _, rec = _proc_record(t0)
    rec["roi"] = {"x": 250, "y": 250, "w": 40, "h": 40}
    with pytest.raises(InvalidInput):
        make_processing_saver(db, "rev1", "C-001", a)(rec, None)


def _followup_record(t0, t1, algorithm=None, params=None):
    res = compare_timepoints(t0, t1, algorithm=algorithm, params=params, roi=ROI(*FOLLOWUP_ROI))
    return make_followup_record(res, sha_a="a" * 64, name_a="t0.png", label_a="2026-12-01", sha_b="b" * 64, name_b="t1.png",
                                label_b="2026-12-08", created_by="rev1@test.com", case_id="C-001", notes="n").to_firestore_dict()


def test_followup_saved_on_later_image_and_restorable(env):
    db, a, b, t0, t1 = env
    rec = _followup_record(t0, t1, "gaussian", {"ksize": 5})
    run = make_followup_saver(db, "rev1", "C-001", a, b)(rec, PNG(t0))
    runs = db.list_runs("rev1", "C-001", b)
    assert len(runs) == 1 and runs[0]["algorithm"] == FOLLOWUP_ALGORITHM and runs[0]["params"]["image_a_id"] == a
    assert runs[0]["features"]["delta"]["area_ratio"] == pytest.approx(rec["delta"]["area_ratio"])
    assert db.list_runs("rev1", "C-001", a) == []
    restored = restore_settings(runs_to_records(db.list_runs("rev1", "C-001"))[0])
    assert restored["algorithm"] == "gaussian" and restored["params"]["ksize"] == 5 and restored["roi"] == ROI(*FOLLOWUP_ROI)
    assert run["duplicate"] is False and make_followup_saver(db, "rev1", "C-001", a, b)(rec, None)["duplicate"] is True


def test_followup_without_processing_restores_to_none(env):
    db, a, b, t0, t1 = env
    make_followup_saver(db, "rev1", "C-001", a, b)(_followup_record(t0, t1), None)
    assert restore_settings(runs_to_records(db.list_runs("rev1", "C-001"))[0])["algorithm"] is None


def test_runs_to_records_skips_foreign_runs(env):
    db, a, _, t0, _ = env
    db.add_run("rev1", "C-001", a, algorithm="CLAHE", params={"clip": 2}, features={"mean": 1})          # 다른 담당자 형식
    db.add_run("rev1", "C-001", a, algorithm="clahe", params={}, features={})                           # kind 없음
    _, rec = _proc_record(t0)
    make_processing_saver(db, "rev1", "C-001", a)(rec, None)
    recs = runs_to_records(db.list_runs("rev1", "C-001"))
    assert len(recs) == 1 and recs[0]["algorithm"] == "clahe" and recs[0]["algorithm_label"]


def test_saved_values_are_firestore_safe(env):
    db, a, b, t0, t1 = env
    make_followup_saver(db, "rev1", "C-001", a, b)(_followup_record(t0, t1, "otsu"), None)
    _, rec = _proc_record(t0, key="canny")
    make_processing_saver(db, "rev1", "C-001", a)(rec, None)
    import json
    for r in db.list_runs("rev1", "C-001"):
        json.dumps(r, allow_nan=False)       # inf/NaN/numpy 없음


# ----------------------------------------------------------------------------- 화면
def _script(db, uid, case_id):
    from app.team_pages import render_case_image_tools
    render_case_image_tools(db, uid, case_id)


def _app(db, uid):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_function(_script, args=(db, uid, "C-001"), default_timeout=90).run()
    assert not at.exception, at.exception
    return at


def test_team_page_processing_save_goes_to_db(env):
    db, a, _, _, _ = env
    at = _app(db, "rev1")

    next(r for r in at.radio if r.key == "tp_tool").set_value(
        "영상처리 · ROI 분석"
    ).run()

    assert not at.error and len(at.tabs) == 5
    next(b for b in at.button if b.key == "ip_save").click().run()
    assert at.success and len(db.list_runs("rev1", "C-001")) == 1
    next(b for b in at.button if b.key == "ip_save").click().run()
    assert len(db.list_runs("rev1", "C-001")) == 1           # 중복 저장 안 됨


def test_team_page_followup_save_and_previous_settings(env):
    db, a, b, _, _ = env
    at = _app(db, "rev1")
    next(r for r in at.radio if r.key == "tp_tool").set_value("경과 영상 비교").run()
    assert not at.exception and not at.error
    next(b_ for b_ in at.button if b_.key == "fu_save").click().run()
    runs = db.list_runs("rev1", "C-001")
    assert len(runs) == 1 and runs[0]["algorithm"] == FOLLOWUP_ALGORITHM and runs[0]["image_id"] == b


def test_team_page_non_reviewer_sees_notice_and_save_fails_cleanly(env):
    db, *_ = env
    at = _app(db, "adm")

    next(r for r in at.radio if r.key == "tp_tool").set_value(
        "영상처리 · ROI 분석"
    ).run()

    assert any("검토 담당자" in i.value for i in at.info)
    next(b for b in at.button if b.key == "ip_save").click().run()
    assert at.error and db.list_runs("adm", "C-001") == []
    assert len(at.session_state["ip_history"]) == 0


def test_team_page_hides_other_users_case(env):
    db, *_ = env
    at = _app(db, "rev2")                                    # 배정되지 않은 검토 담당자
    assert at.error and not at.tabs


def test_followup_needs_two_images(tmp_path):
    store = MemoryStore()
    db = PacsDB(store, LocalFileStore(tmp_path / "f"))
    store.set("users/reg1", {"role": "registrar", "email": "r@t.com", "name": "r"})
    db.create_case("reg1", "C-001", "CT", "2026-12-01")
    db.add_image("reg1", "C-001", "t0.png", PNG(make_followup_pair()[0]))
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_function(_script, args=(db, "reg1", "C-001"), default_timeout=60).run()
    next(r for r in at.radio if r.key == "tp_tool").set_value("경과 영상 비교").run()
    assert any("2개 이상" in i.value for i in at.info) and not at.exception


# ----------------------------------------------------------------------------- 실행형 앱(로그인 -> 케이스 -> 영상 도구)
from pacs_db import AuthError  # noqa: E402


class FakeAuth:
    """Firebase 없이 AuthClient 흉내: 가입한 계정만 로그인, uid 는 이메일 앞부분."""
    accounts = {"rev1@test.com": ("pw-rev1-123", "rev1"), "adm@test.com": ("pw-adm-1234", "adm"), "reg1@test.com": ("pw-reg1-123", "reg1")}

    def sign_in(self, email, password):
        pw_uid = self.accounts.get(email.strip())
        if not pw_uid or pw_uid[0] != password:
            raise AuthError("이메일 또는 비밀번호를 확인해 주세요.")
        return {"uid": pw_uid[1], "email": email.strip()}

    def sign_up(self, email, password):
        if email.strip() in self.accounts:
            raise AuthError("가입할 수 없습니다. 기존 계정으로 로그인해 보세요.")
        uid = "new_" + email.split("@")[0]
        self.accounts[email.strip()] = (password, uid)
        return {"uid": uid, "email": email.strip()}


def _team_script(db, auth):
    from app.team_app import run_app
    run_app(db, auth)


def _team_at(db):
    from streamlit.testing.v1 import AppTest
    return AppTest.from_function(_team_script, args=(db, FakeAuth()), default_timeout=90).run()


def _login(at, email, pw, tab="in"):
    next(t for t in at.text_input if t.key == f"tp_email_{tab}").set_value(email)
    next(t for t in at.text_input if t.key == f"tp_pw_{tab}").set_value(pw)
    next(b for b in at.button if b.key == f"tp_submit_{tab}").click().run()
    assert not at.exception, at.exception


def test_app_wrong_password_shows_error_and_stays_logged_out(env):
    db, *_ = env
    at = _team_at(db)
    _login(at, "rev1@test.com", "wrong-password")
    assert at.error and "uid" not in at.session_state and not at.sidebar.button


def test_app_reviewer_login_sees_assigned_case_and_tools(env):
    db, *_ = env
    at = _team_at(db)
    _login(at, "rev1@test.com", "pw-rev1-123")

    next(r for r in at.radio if r.key == "tp_tool").set_value(
        "영상처리 · ROI 분석"
    ).run()

    assert not at.error and at.session_state["uid"] == "rev1"
    next(b for b in at.button if b.key == "ip_save").click().run()
    assert len(db.list_runs("rev1", "C-001")) == 1               # 로그인 -> 처리 -> DB 저장까지 연결됨


def test_app_registrar_sees_notice_and_cannot_save(env):
    db, *_ = env
    at = _team_at(db)
    _login(at, "reg1@test.com", "pw-reg1-123")

    next(r for r in at.radio if r.key == "tp_tool").set_value(
        "영상처리 · ROI 분석"
    ).run()
    assert any("검토 담당자" in i.value for i in at.info)
    next(b for b in at.button if b.key == "ip_save").click().run()
    assert at.error and db.list_runs("adm", "C-001") == []


def test_app_signup_creates_lowest_role_and_sees_no_cases(env):
    db, *_ = env
    at = _team_at(db)
    _login(at, "newbie@test.com", "pw-new-12345", tab="up")
    assert db.get_user("new_newbie").role == "registrar"
    assert any("볼 수 있는 케이스가 없습니다" in i.value for i in at.info)


def test_app_logout_returns_to_login(env):
    db, *_ = env
    at = _team_at(db)
    _login(at, "rev1@test.com", "pw-rev1-123")
    next(b for b in at.sidebar.button if b.key == "tp_logout").click().run()
    assert "uid" not in at.session_state and any(t.key == "tp_email_in" for t in at.text_input)


def test_app_work_panel_full_flow_admin_assigns_reviewer_finishes(tmp_path):
    store = MemoryStore()
    db = PacsDB(store, LocalFileStore(tmp_path / "f"))
    for uid, role in [("reg1", "registrar"), ("rev1", "reviewer"), ("adm", "admin")]:
        store.set(f"users/{uid}", {"role": role, "email": f"{uid}@test.com", "name": uid})
    db.create_case("reg1", "C-009", "CT", "2026-12-01")
    db.add_image("reg1", "C-009", "a.png", PNG(make_followup_pair()[0]))
    at = _team_at(db)
    _login(at, "adm@test.com", "pw-adm-1234")
    next(b for b in at.button if b.key == "tp_assign").click().run()
    assert db.get_case("adm", "C-009")["assigned_to"] == "rev1"
    next(b for b in at.sidebar.button if b.key == "tp_logout").click().run()
    at2 = _team_at(db)
    _login(at2, "rev1@test.com", "pw-rev1-123")
    next(b for b in at2.button if b.key == "tp_start").click().run()
    assert db.get_case("rev1", "C-009")["status"] == "in_review"
    next(b for b in at2.button if b.key == "tp_done").click().run()              # 리포트 없이 완료 시도
    assert at2.error and db.get_case("rev1", "C-009")["status"] == "in_review"
    next(t for t in at2.text_area if t.key == "tp_report").set_value("소견 요약").run()
    next(b for b in at2.button if b.key == "tp_done").click().run()
    assert db.get_case("rev1", "C-009")["status"] == "done" and db.list_notes("rev1", "C-009", kind="report")


# ----------------------------------------------------------------------------- 체험 모드(team_demo.py)
def _demo_at():
    from streamlit.testing.v1 import AppTest
    os.environ["PACS_DB_PATH"] = PATH
    return AppTest.from_file(str(ROOT / "team_demo.py"), default_timeout=90).run()



def test_demo_mode_reviewer_can_process_and_save():
    at = _demo_at()
    assert not at.exception and any("체험 계정" in i.value for i in at.info)

    _login(at, "reviewer@demo.test", "demo-review-1234")

    # 영상처리 화면 선택
    next(r for r in at.radio if r.key == "tp_tool").set_value(
        "영상처리 · ROI 분석"
    ).run()

    assert not at.error and len(at.tabs) == 5

    next(b for b in at.button if b.key == "ip_save").click().run()
    assert at.success                                              # 체험 케이스는 '검토 중' 이라 바로 저장됨


def test_demo_mode_wrong_password_and_registrar_view():
    at = _demo_at()
    _login(at, "admin@demo.test", "bad-password")
    assert at.error
    at2 = _demo_at()
    _login(at2, "registrar@demo.test", "demo-regist-1234")
    assert not at2.error and any("검토 담당자" in i.value for i in at2.info)
