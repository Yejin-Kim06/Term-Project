"""PACS 데이터 서비스. Streamlit 화면과 영상처리 코드는 이 클래스만 호출합니다.

모든 메서드의 첫 인자는 로그인한 사용자의 uid입니다. 역할은 세션 값이 아니라
호출할 때마다 users/{uid}에서 다시 읽어 서버에서 검사합니다.
"""
import json
import re
from datetime import datetime, timezone

from . import permissions as perm
from .errors import Duplicate, InvalidInput, InvalidTransition, NotFound, PermissionDenied
from .permissions import User

CASE_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
EXAM_TYPES = ("CT", "MR", "XR", "US", "MG", "NM", "PT")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def to_plain(value):
    """numpy 값이 섞여 있어도 Firestore에 저장 가능한 순수 파이썬 값으로 바꿉니다."""
    def default(obj):
        if hasattr(obj, "tolist"):
            return obj.tolist()
        if hasattr(obj, "item"):
            return obj.item()
        raise TypeError(f"저장할 수 없는 값입니다: {type(obj).__name__}")
    try:
        return json.loads(json.dumps(value, default=default))
    except (TypeError, ValueError) as error:
        raise InvalidInput(str(error)) from error


def _check_date(value, label):
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except (TypeError, ValueError):
        raise InvalidInput(f"{label}은(는) YYYY-MM-DD 형식으로 입력하세요.") from None


class PacsDB:
    def __init__(self, store, files, clock=_now):
        self.store = store
        self.files = files
        self.now = clock

    # ---------- 사용자·역할 ----------
    def ensure_profile(self, uid, email="", name=""):
        """로그인 직후 호출합니다. 처음이면 가장 기본 역할(registrar)로 프로필을 만듭니다."""
        profile = {"role": "registrar", "email": email, "name": name, "created_at": self.now()}
        self.store.create(f"users/{uid}", profile)
        return self.get_user(uid)

    def get_user(self, uid) -> User:
        data = self.store.get(f"users/{uid}") if uid else None
        if not data or data.get("role") not in perm.ROLES:
            raise PermissionDenied("사용 권한이 없는 계정입니다.")
        return User(uid=uid, role=data["role"], email=data.get("email", ""), name=data.get("name", ""))

    def set_role(self, uid, target_uid, role):
        self._require(uid, "admin")
        if role not in perm.ROLES:
            raise InvalidInput("올바르지 않은 역할입니다.")
        if not self.store.get(f"users/{target_uid}"):
            raise NotFound("대상 사용자를 찾을 수 없습니다.")
        self.store.update(f"users/{target_uid}", {"role": role})

    def list_users(self, uid, role=None):
        self._require(uid, "admin")
        equals = {"role": role} if role else None
        return sorted(self.store.query("users", equals), key=lambda item: item.get("email", ""))

    # ---------- 케이스 ----------
    def create_case(self, uid, case_no, exam_type, exam_date, description="", source="",
                    source_url="", license=""):
        user = self._require(uid, "registrar", "admin")
        case_no = (case_no or "").strip()
        if not CASE_ID.match(case_no):
            raise InvalidInput("케이스 ID는 영문·숫자·-·_ 1~40자로 입력하세요.")
        if exam_type not in EXAM_TYPES:
            raise InvalidInput("검사 종류를 선택하세요.")
        _check_date(exam_date, "검사일")
        if len(description) > 500 or len(source) > 200:
            raise InvalidInput("설명은 500자, 출처는 200자 이하로 입력하세요.")
        if len(source_url) > 300 or len(license) > 100:
            raise InvalidInput("출처 주소는 300자, 라이선스는 100자 이하로 입력하세요.")
        case = {
            "case_no": case_no, "exam_type": exam_type, "exam_date": exam_date,
            "description": description.strip(), "source": source.strip(),
            "source_url": source_url.strip(), "license": license.strip(),
            "is_mock": True,  # 모든 케이스는 교육용 모의 케이스입니다.
            "status": "received", "created_by": user.uid, "assigned_to": None,
            "created_at": self.now(), "updated_at": self.now(),
        }
        if not self.store.create(f"cases/{case_no}", case):
            raise Duplicate("이미 등록된 케이스 ID입니다.")
        self._log(case_no, "created", user.uid, to="received")
        return {**case, "id": case_no}

    def get_case(self, uid, case_id):
        user = self.get_user(uid)
        case = self.store.get(f"cases/{case_id}")
        if case is None:
            raise NotFound("케이스를 찾을 수 없습니다.")
        if not perm.can_read_case(user, case):
            raise PermissionDenied("이 케이스를 볼 수 있는 권한이 없습니다.")
        return {**case, "id": case_id}

    def list_cases(self, uid, status=None, exam_type=None, text=None,
                   date_from=None, date_to=None, assigned_to=None):
        """역할 범위 안에서 검색·필터합니다. 최신 등록순으로 돌려줍니다."""
        user = self.get_user(uid)
        equals = {}
        if user.role == "registrar":
            equals["created_by"] = user.uid
        elif user.role == "reviewer":
            equals["assigned_to"] = user.uid
        elif assigned_to:
            equals["assigned_to"] = assigned_to
        if status:
            equals["status"] = status
        if exam_type:
            equals["exam_type"] = exam_type
        needle = (text or "").strip().lower()
        result = []
        for case in self.store.query("cases", equals):
            if date_from and case["exam_date"] < date_from:
                continue
            if date_to and case["exam_date"] > date_to:
                continue
            if needle and needle not in f'{case["case_no"]} {case.get("description", "")}'.lower():
                continue
            result.append(case)
        return sorted(result, key=lambda item: item["created_at"], reverse=True)

    def split_work(self, uid):
        """처리할 업무와 완료된 업무를 나눕니다."""
        cases = self.list_cases(uid)
        return {"todo": [c for c in cases if c["status"] in perm.TODO_STATUSES],
                "done": [c for c in cases if c["status"] == "done"]}

    # ---------- 배정·상태 ----------
    def assign_case(self, uid, case_id, reviewer_uid):
        user = self._require(uid, "admin")
        case = self._case(case_id)
        if case["status"] not in ("received", "assigned"):
            raise InvalidTransition("검토가 시작된 케이스는 다시 배정할 수 없습니다.")
        reviewer = self.store.get(f"users/{reviewer_uid}")
        if not reviewer or reviewer.get("role") != "reviewer":
            raise InvalidInput("검토 담당자 역할의 사용자만 배정할 수 있습니다.")
        self.store.update(f"cases/{case_id}", {
            "assigned_to": reviewer_uid, "status": "assigned", "updated_at": self.now()})
        self._log(case_id, "assigned", user.uid, from_=case["status"], to="assigned",
                  reason=f"담당자: {reviewer.get('email') or reviewer_uid}")

    def change_status(self, uid, case_id, new_status, reason=""):
        user = self.get_user(uid)
        case = self._case(case_id)
        rule = perm.TRANSITIONS.get((case["status"], new_status))
        if rule is None:
            raise InvalidTransition(
                f"'{perm.STATUS_LABEL.get(case['status'])}' 상태에서 "
                f"'{perm.STATUS_LABEL.get(new_status, new_status)}'(으)로 바꿀 수 없습니다.")
        actor, needs_reason = rule
        allowed = (user.role == "admin") if actor == "admin" else (
            user.role == "reviewer" and case.get("assigned_to") == user.uid)
        if not allowed:
            raise PermissionDenied("이 상태 변경을 할 수 있는 권한이 없습니다.")
        if needs_reason and not reason.strip():
            raise InvalidInput("사유를 입력하세요.")
        if new_status == "done" and not self.store.query(
                f"cases/{case_id}/notes", {"kind": "report"}):
            raise InvalidTransition("요약 리포트를 작성한 뒤에 완료할 수 있습니다.")
        self.store.update(f"cases/{case_id}", {"status": new_status, "updated_at": self.now()})
        self._log(case_id, "status", user.uid, from_=case["status"], to=new_status, reason=reason.strip())

    def list_history(self, uid, case_id):
        self.get_case(uid, case_id)
        return sorted(self.store.query(f"cases/{case_id}/history"), key=lambda item: item["at"])

    # ---------- 영상 ----------
    def add_image(self, uid, case_id, filename, data):
        user = self._require(uid, "registrar", "admin")
        case = self._case(case_id)
        if user.role == "registrar" and case["created_by"] != user.uid:
            raise PermissionDenied("본인이 등록한 케이스에만 영상을 추가할 수 있습니다.")
        if case["status"] not in perm.IMAGES_ALLOWED_STATUSES:
            raise InvalidTransition("검토가 시작된 케이스에는 영상을 추가할 수 없습니다.")
        info = self.files.save(case_id, "original", filename, data)
        try:
            image_id = self.store.add(f"cases/{case_id}/images", {
                "filename": filename, "file_path": info["path"], "format": info["format"],
                "size": info["size"], "width": info["width"], "height": info["height"],
                "sha256": info["sha256"], "uploaded_by": user.uid, "uploaded_at": self.now()})
        except Exception:
            self.files.delete(info["path"])  # 기록 저장이 실패하면 파일도 지웁니다.
            raise
        return {"id": image_id, **info}

    def list_images(self, uid, case_id):
        self.get_case(uid, case_id)
        return sorted(self.store.query(f"cases/{case_id}/images"), key=lambda item: item["uploaded_at"])

    def read_image(self, uid, case_id, image_id):
        """뷰어용 원본 바이트."""
        self.get_case(uid, case_id)
        return self.files.read(self._image(case_id, image_id)["file_path"])

    def read_result(self, uid, case_id, run_id):
        self.get_case(uid, case_id)
        run = self.store.get(f"cases/{case_id}/runs/{run_id}")
        if not run or not run.get("result_path"):
            raise NotFound("처리 결과 파일이 없습니다.")
        return self.files.read(run["result_path"])

    # ---------- 처리 이력 ----------
    def add_run(self, uid, case_id, image_id, algorithm, params, roi=None,
                features=None, result_bytes=None, result_name="result.png", request_id=None):
        """처리 결과를 기록합니다(영상처리 담당자가 호출).

        request_id를 주면 같은 요청을 다시 보내도 기록이 한 번만 만들어집니다.
        """
        user = self.get_user(uid)
        case = self._case(case_id)
        if user.role != "reviewer" or case.get("assigned_to") != user.uid:
            raise PermissionDenied("배정된 검토 담당자만 처리 결과를 저장할 수 있습니다.")
        if case["status"] not in perm.RUNS_ALLOWED_STATUSES:
            raise InvalidTransition("'검토 중' 상태에서만 처리 결과를 저장할 수 있습니다.")
        image = self._image(case_id, image_id)
        if not (algorithm or "").strip():
            raise InvalidInput("알고리즘 이름이 필요합니다.")
        params = to_plain(params or {})
        features = to_plain(features or {})
        roi = self._check_roi(roi, image)
        if request_id is not None and not re.match(r"^[A-Za-z0-9_-]{8,64}$", request_id):
            raise InvalidInput("request_id는 영문·숫자·-·_ 8~64자여야 합니다.")

        if request_id:
            existing = self.store.get(f"cases/{case_id}/runs/{request_id}")
            if existing:
                return {**existing, "id": request_id, "duplicate": True}

        result_info = self.files.save(case_id, "result", result_name, result_bytes) if result_bytes else None
        run = {
            "image_id": image_id, "algorithm": algorithm.strip(), "params": params, "roi": roi,
            "features": features, "result_path": result_info["path"] if result_info else None,
            "result_sha256": result_info["sha256"] if result_info else None,
            "run_by": user.uid, "run_at": self.now(),
        }
        try:
            if request_id:
                if not self.store.create(f"cases/{case_id}/runs/{request_id}", run):
                    raise Duplicate("이미 저장된 요청입니다.")
                run_id = request_id
            else:
                run_id = self.store.add(f"cases/{case_id}/runs", run)
        except Exception:
            if result_info:
                self.files.delete(result_info["path"])  # 결과 파일과 기록이 어긋나지 않게 정리합니다.
            raise
        return {**run, "id": run_id, "duplicate": False}

    def list_runs(self, uid, case_id, image_id=None):
        self.get_case(uid, case_id)
        equals = {"image_id": image_id} if image_id else None
        return sorted(self.store.query(f"cases/{case_id}/runs", equals), key=lambda item: item["run_at"])

    # ---------- 메모·리포트 ----------
    def add_note(self, uid, case_id, text, kind="memo", run_ids=None):
        user = self.get_user(uid)
        case = self._case(case_id)
        if user.role != "reviewer" or case.get("assigned_to") != user.uid:
            raise PermissionDenied("배정된 검토 담당자만 메모·리포트를 작성할 수 있습니다.")
        if case["status"] not in perm.NOTES_ALLOWED_STATUSES:
            raise InvalidTransition("'검토 중' 상태에서만 메모·리포트를 작성할 수 있습니다.")
        if kind not in ("memo", "report"):
            raise InvalidInput("메모 또는 리포트만 작성할 수 있습니다.")
        text = (text or "").strip()
        if not text or len(text) > 2000:
            raise InvalidInput("내용은 공백을 제외해 1~2000자로 입력하세요.")
        run_ids = list(run_ids or [])
        for run_id in run_ids:
            if not self.store.get(f"cases/{case_id}/runs/{run_id}"):
                raise InvalidInput("연결할 처리 이력을 찾을 수 없습니다.")
        note = {"kind": kind, "text": text, "run_ids": run_ids, "author": user.uid,
                "created_at": self.now(), "updated_at": self.now(), "revisions": []}
        return {**note, "id": self.store.add(f"cases/{case_id}/notes", note)}

    def edit_note(self, uid, case_id, note_id, text):
        user = self.get_user(uid)
        case = self._case(case_id)
        note = self.store.get(f"cases/{case_id}/notes/{note_id}")
        if note is None:
            raise NotFound("메모를 찾을 수 없습니다.")
        if note["author"] != user.uid:
            raise PermissionDenied("작성자만 수정할 수 있습니다.")
        if case["status"] not in perm.NOTES_ALLOWED_STATUSES:
            raise InvalidTransition("'검토 중' 상태에서만 수정할 수 있습니다.")
        text = (text or "").strip()
        if not text or len(text) > 2000:
            raise InvalidInput("내용은 공백을 제외해 1~2000자로 입력하세요.")
        revisions = note.get("revisions", []) + [{"text": note["text"], "at": note["updated_at"]}]
        self.store.update(f"cases/{case_id}/notes/{note_id}",
                          {"text": text, "updated_at": self.now(), "revisions": revisions})

    def list_notes(self, uid, case_id, kind=None):
        self.get_case(uid, case_id)
        equals = {"kind": kind} if kind else None
        return sorted(self.store.query(f"cases/{case_id}/notes", equals), key=lambda item: item["created_at"])

    # ---------- 내부 ----------
    def _require(self, uid, *roles):
        user = self.get_user(uid)
        if user.role not in roles:
            raise PermissionDenied("이 작업을 할 수 있는 권한이 없습니다.")
        return user

    def _case(self, case_id):
        case = self.store.get(f"cases/{case_id}")
        if case is None:
            raise NotFound("케이스를 찾을 수 없습니다.")
        return case

    def _image(self, case_id, image_id):
        image = self.store.get(f"cases/{case_id}/images/{image_id}")
        if image is None:
            raise NotFound("영상을 찾을 수 없습니다.")
        return image

    def _log(self, case_id, kind, by, from_=None, to=None, reason=""):
        self.store.add(f"cases/{case_id}/history", {
            "type": kind, "from": from_, "to": to, "by": by, "reason": reason, "at": self.now()})

    @staticmethod
    def _check_roi(roi, image):
        if roi is None:
            return None
        try:
            x, y, w, h = (int(roi[key]) for key in ("x", "y", "w", "h"))
        except (KeyError, TypeError, ValueError):
            raise InvalidInput("ROI는 x, y, w, h 정수가 필요합니다.") from None
        if x < 0 or y < 0 or w <= 0 or h <= 0:
            raise InvalidInput("ROI 좌표와 크기가 올바르지 않습니다.")
        if x + w > image["width"] or y + h > image["height"]:
            raise InvalidInput("ROI가 영상 범위를 벗어났습니다.")
        return {"x": x, "y": y, "w": w, "h": h}
