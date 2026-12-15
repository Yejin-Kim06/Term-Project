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
