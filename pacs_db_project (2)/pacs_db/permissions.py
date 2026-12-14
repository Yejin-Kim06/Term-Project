"""역할, 상태, 상태 전이 규칙. 화면이 아니라 이 규칙이 실제 권한을 결정합니다."""
from dataclasses import dataclass

ROLES = ("registrar", "reviewer", "admin")
ROLE_LABEL = {"registrar": "등록 담당자", "reviewer": "검토 담당자", "admin": "관리 담당자"}

STATUSES = ("received", "assigned", "in_review", "needs_rework", "done")
STATUS_LABEL = {
    "received": "접수",
    "assigned": "배정",
    "in_review": "검토 중",
    "needs_rework": "보완 필요",
    "done": "완료",
}

# (현재 상태, 다음 상태) -> (실행 주체, 사유 필요 여부)
#   assignee = 해당 케이스에 배정된 검토 담당자
# 접수 -> 배정은 assign_case()에서 관리 담당자만 수행합니다.
TRANSITIONS = {
    ("assigned", "in_review"): ("assignee", False),
    ("in_review", "needs_rework"): ("assignee", True),
    ("needs_rework", "in_review"): ("assignee", False),
    ("in_review", "done"): ("assignee", False),
    ("done", "in_review"): ("admin", True),
}

# 상태별로 허용하는 동작 (검토 업무 요구사항: 상태별 허용 동작)
RUNS_ALLOWED_STATUSES = ("in_review",)
NOTES_ALLOWED_STATUSES = ("in_review",)
IMAGES_ALLOWED_STATUSES = ("received", "assigned", "needs_rework")
TODO_STATUSES = ("received", "assigned", "in_review", "needs_rework")


@dataclass(frozen=True)
class User:
    uid: str
    role: str
    email: str = ""
    name: str = ""


def can_read_case(user: User, case: dict) -> bool:
    if user.role == "admin":
        return True
    if user.role == "registrar":
        return case.get("created_by") == user.uid
    if user.role == "reviewer":
        return case.get("assigned_to") == user.uid
    return False
