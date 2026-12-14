import pytest
from conftest import make_png
from pacs_db import (Duplicate, InvalidInput, InvalidTransition, NotFound, PermissionDenied)


# ---------- 로그인·역할 ----------
def test_unknown_uid_has_no_access(env):
    db, _ = env
    with pytest.raises(PermissionDenied):
        db.list_cases("ghost")
    with pytest.raises(PermissionDenied):
        db.list_cases(None)


def test_new_profile_gets_lowest_default_role_only(env):
    db, store = env
    user = db.ensure_profile("new1", "n@test.com")
    assert user.role == "registrar"
    store.update("users/new1", {"role": "admin"})
    assert db.ensure_profile("new1", "n@test.com").role == "admin"  # 기존 역할을 덮어쓰지 않음


def test_only_admin_can_change_roles(env):
    db, _ = env
    with pytest.raises(PermissionDenied):
        db.set_role("reg1", "reg2", "admin")
    db.set_role("adm", "reg2", "reviewer")
    assert db.get_user("reg2").role == "reviewer"


# ---------- 케이스 ----------
def test_create_case_validation(env):
    db, _ = env
    with pytest.raises(InvalidInput):
        db.create_case("reg1", "bad id!", "CT", "2026-12-01")
    with pytest.raises(InvalidInput):
        db.create_case("reg1", "C-1", "XX", "2026-12-01")
    with pytest.raises(InvalidInput):
        db.create_case("reg1", "C-1", "CT", "2026-13-40")
    with pytest.raises(PermissionDenied):
        db.create_case("rev1", "C-1", "CT", "2026-12-01")


def test_duplicate_case_id_rejected(env):
    db, _ = env
    db.create_case("reg1", "C-1", "CT", "2026-12-01")
    with pytest.raises(Duplicate):
        db.create_case("reg2", "C-1", "MR", "2026-12-02")


def test_case_visibility_by_role(env):
    db, _ = env
    db.create_case("reg1", "C-1", "CT", "2026-12-01")
    db.create_case("reg2", "C-2", "MR", "2026-12-02")
    assert [c["id"] for c in db.list_cases("reg1")] == ["C-1"]
    assert {c["id"] for c in db.list_cases("adm")} == {"C-1", "C-2"}
    assert db.list_cases("rev1") == []  # 배정 전에는 검토 담당자에게 보이지 않음
    with pytest.raises(PermissionDenied):
        db.get_case("reg1", "C-2")
    with pytest.raises(NotFound):
        db.get_case("adm", "NOPE")


def test_search_and_filters(env):
    db, _ = env
    db.create_case("reg1", "C-1", "CT", "2026-12-01", "흉부 검사")
    db.create_case("reg1", "C-2", "MR", "2026-12-10", "뇌 검사")
    assert [c["id"] for c in db.list_cases("adm", exam_type="MR")] == ["C-2"]
    assert [c["id"] for c in db.list_cases("adm", text="흉부")] == ["C-1"]
    assert [c["id"] for c in db.list_cases("adm", date_from="2026-12-05")] == ["C-2"]
    assert [c["id"] for c in db.list_cases("adm", status="received", date_to="2026-12-05")] == ["C-1"]


# ---------- 영상 ----------
def test_add_image_rules(env):
    db, _ = env
    db.create_case("reg1", "C-1", "CT", "2026-12-01")
    with pytest.raises(InvalidInput):
        db.add_image("reg1", "C-1", "doc.txt", b"not an image")
    with pytest.raises(PermissionDenied):
        db.add_image("reg2", "C-1", "a.png", make_png())  # 다른 등록자
    with pytest.raises(PermissionDenied):
        db.add_image("rev1", "C-1", "a.png", make_png())
    image = db.add_image("reg1", "C-1", "a.png", make_png(8, 6))
    assert db.read_image("reg1", "C-1", image["id"]) == make_png(8, 6)
    assert len(db.list_images("adm", "C-1")) == 1


def test_image_failed_record_removes_file(env):
    db, store = env
    db.create_case("reg1", "C-1", "CT", "2026-12-01")
    store.fail_on = ("images",)
    with pytest.raises(RuntimeError):
        db.add_image("reg1", "C-1", "a.png", make_png())
    assert not [p for p in db.files.root.rglob("*") if p.is_file()]


# ---------- 배정·상태 전이 ----------
def test_assign_rules(env):
    db, _ = env
    db.create_case("reg1", "C-1", "CT", "2026-12-01")
    with pytest.raises(PermissionDenied):
        db.assign_case("reg1", "C-1", "rev1")
    with pytest.raises(InvalidInput):
        db.assign_case("adm", "C-1", "reg2")  # 검토 담당자가 아님
    db.assign_case("adm", "C-1", "rev1")
    assert db.get_case("rev1", "C-1")["status"] == "assigned"
    db.assign_case("adm", "C-1", "rev2")  # 검토 시작 전에는 재배정 가능
    assert db.list_cases("rev1") == []


def test_full_flow_and_history(case_in_review):
    db, _, image_id = case_in_review
    run = db.add_run("rev1", "C-001", image_id, "CLAHE", {"clip": 2.0})
    db.add_note("rev1", "C-001", "경계가 선명해짐", run_ids=[run["id"]])
    with pytest.raises(InvalidTransition):  # 리포트 없이 완료 불가
        db.change_status("rev1", "C-001", "done")
    db.add_note("rev1", "C-001", "요약: 이상 없음(교육용)", kind="report")
    db.change_status("rev1", "C-001", "done")
    assert db.split_work("rev1") == {"todo": [], "done": [db.get_case("rev1", "C-001")]}
    steps = [(h["type"], h["to"]) for h in db.list_history("adm", "C-001")]
    assert steps == [("created", "received"), ("assigned", "assigned"),
                     ("status", "in_review"), ("status", "done")]


def test_invalid_and_unauthorized_transitions(case_in_review):
    db, _, _ = case_in_review
    with pytest.raises(InvalidTransition):
        db.change_status("rev1", "C-001", "assigned")
    with pytest.raises(PermissionDenied):
        db.change_status("rev2", "C-001", "needs_rework", "사유")  # 배정되지 않은 검토자
    with pytest.raises(PermissionDenied):
        db.change_status("adm", "C-001", "needs_rework", "사유")
    with pytest.raises(InvalidInput):
        db.change_status("rev1", "C-001", "needs_rework", "  ")  # 사유 필요
    db.change_status("rev1", "C-001", "needs_rework", "ROI 재확인")
    db.change_status("rev1", "C-001", "in_review")


def test_reopen_done_case_is_admin_only_and_logged(case_in_review):
    db, _, _ = case_in_review
    db.add_note("rev1", "C-001", "요약", kind="report")
    db.change_status("rev1", "C-001", "done")
    with pytest.raises(PermissionDenied):
        db.change_status("rev1", "C-001", "in_review", "수정")
    with pytest.raises(InvalidInput):
        db.change_status("adm", "C-001", "in_review", "")
    db.change_status("adm", "C-001", "in_review", "측정값 정정")
    last = db.list_history("adm", "C-001")[-1]
    assert (last["from"], last["to"], last["reason"], last["by"]) == ("done", "in_review", "측정값 정정", "adm")


# ---------- 처리 이력 ----------
def test_run_permissions_and_status(env, case_in_review):
    db, _, image_id = case_in_review
    with pytest.raises(PermissionDenied):
        db.add_run("rev2", "C-001", image_id, "CLAHE", {})
    with pytest.raises(PermissionDenied):
        db.add_run("reg1", "C-001", image_id, "CLAHE", {})
    db.change_status("rev1", "C-001", "needs_rework", "재확인")
    with pytest.raises(InvalidTransition):
        db.add_run("rev1", "C-001", image_id, "CLAHE", {})


def test_run_validation(case_in_review):
    db, _, image_id = case_in_review
    with pytest.raises(InvalidInput):
        db.add_run("rev1", "C-001", image_id, "", {})
    with pytest.raises(InvalidInput):
        db.add_run("rev1", "C-001", image_id, "Otsu", {}, roi={"x": 0, "y": 0, "w": 0, "h": 5})
    with pytest.raises(InvalidInput):
        db.add_run("rev1", "C-001", image_id, "Otsu", {}, roi={"x": 5, "y": 0, "w": 8, "h": 5})  # 영상 8x6 초과
    with pytest.raises(InvalidInput):
        db.add_run("rev1", "C-001", image_id, "Otsu", {}, roi={"x": "a"})
    with pytest.raises(NotFound):
        db.add_run("rev1", "C-001", "nope", "Otsu", {})
    with pytest.raises(InvalidInput):
        db.add_run("rev1", "C-001", image_id, "Otsu", {"bad": object()})


def test_run_with_numpy_like_values_and_result_file(case_in_review):
    db, _, image_id = case_in_review

    class Fake:  # numpy 스칼라·배열처럼 tolist/item을 가진 값
        def __init__(self, value): self.value = value
        def tolist(self): return self.value

    run = db.add_run("rev1", "C-001", image_id, "Histogram", {"bins": 256},
                     roi={"x": 1, "y": 1, "w": 4, "h": 4},
                     features={"mean": 12.5, "hist": Fake([1, 2, 3])},
                     result_bytes=make_png(8, 6), request_id="req-00000001")
    assert run["features"]["hist"] == [1, 2, 3]
    assert db.read_result("rev1", "C-001", run["id"]) == make_png(8, 6)
    assert db.read_result("adm", "C-001", run["id"]) == make_png(8, 6)


def test_duplicate_request_creates_one_record(case_in_review):
    db, _, image_id = case_in_review
    first = db.add_run("rev1", "C-001", image_id, "Median", {"k": 3},
                       result_bytes=make_png(), request_id="req-00000002")
    again = db.add_run("rev1", "C-001", image_id, "Median", {"k": 3},
                       result_bytes=make_png(), request_id="req-00000002")
    assert not first["duplicate"] and again["duplicate"]
    assert len(db.list_runs("rev1", "C-001")) == 1
    assert len([p for p in db.files.root.rglob("result/*") if p.is_file()]) == 1


def test_failed_run_record_removes_result_file(case_in_review):
    db, store, image_id = case_in_review
    store.fail_on = ("runs",)
    with pytest.raises(RuntimeError):
        db.add_run("rev1", "C-001", image_id, "Median", {}, result_bytes=make_png())
    assert not [p for p in db.files.root.rglob("result/*") if p.is_file()]
    store.fail_on = ()
    assert db.list_runs("rev1", "C-001") == []


# ---------- 메모·리포트 ----------
def test_note_permissions_validation_and_revisions(case_in_review):
    db, _, _ = case_in_review
    with pytest.raises(PermissionDenied):
        db.add_note("rev2", "C-001", "남의 케이스")
    with pytest.raises(InvalidInput):
        db.add_note("rev1", "C-001", "   ")
    with pytest.raises(InvalidInput):
        db.add_note("rev1", "C-001", "x", run_ids=["nope"])
    note = db.add_note("rev1", "C-001", "첫 메모")
    with pytest.raises(PermissionDenied):
        db.edit_note("rev2", "C-001", note["id"], "가로채기")
    db.edit_note("rev1", "C-001", note["id"], "수정한 메모")
    saved = db.list_notes("adm", "C-001")[0]
    assert saved["text"] == "수정한 메모" and saved["revisions"][0]["text"] == "첫 메모"


def test_notes_not_allowed_after_done(case_in_review):
    db, _, _ = case_in_review
    db.add_note("rev1", "C-001", "리포트", kind="report")
    db.change_status("rev1", "C-001", "done")
    with pytest.raises(InvalidTransition):
        db.add_note("rev1", "C-001", "추가")
