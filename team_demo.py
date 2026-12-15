"""체험 모드: Firebase 없이 같은 화면을 띄운다.   streamlit run team_demo.py

- 로그인은 가짜 인증, 저장소는 메모리(실행을 끄면 모두 사라짐), 영상은 임시 폴더에 둔다.
- 연습·화면 확인용이며 제출용이 아니다. 실제 서비스는 team_main.py(Firebase 연결)를 쓴다.
"""
import glob
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
_cands = [os.environ.get("PACS_DB_PATH", "")] + sorted(glob.glob(str(ROOT / "pacs_db_project*"))) + [str(ROOT)]
_db_path = next((c for c in _cands if c and (pathlib.Path(c) / "pacs_db" / "__init__.py").exists()), None)
if _db_path:
    sys.path.append(_db_path)

import streamlit as st  # noqa: E402

st.set_page_config(page_title="교육용 웹 PACS (체험 모드)", layout="wide")
if _db_path is None:
    st.error("pacs_db 폴더를 찾을 수 없습니다. 저장소 루트의 pacs_db_project 폴더 또는 PACS_DB_PATH 를 확인하세요.")
    st.stop()

from pacs_db import AuthError, LocalFileStore, MemoryStore, PacsDB  # noqa: E402

from app.team_app import run_app  # noqa: E402
from imageproc.synthetic import make_followup_pair  # noqa: E402

ACCOUNTS = {  # 체험용 가짜 계정(실제 Firebase 계정이 아님)
    "admin@demo.test": ("demo-admin-1234", "demo_admin", "admin"),
    "reviewer@demo.test": ("demo-review-1234", "demo_reviewer", "reviewer"),
    "registrar@demo.test": ("demo-regist-1234", "demo_registrar", "registrar"),
}


class DemoAuth:
    def __init__(self):
        self.extra = {}

    def sign_in(self, email, password):
        email = email.strip()
        entry = ACCOUNTS.get(email) or self.extra.get(email)
        if not entry or entry[0] != password:
            raise AuthError("이메일 또는 비밀번호를 확인해 주세요.")
        return {"uid": entry[1], "email": email}

    def sign_up(self, email, password):
        email = email.strip()
        if email in ACCOUNTS or email in self.extra or len(password) < 6:
            raise AuthError("가입할 수 없습니다. 기존 계정으로 로그인해 보세요.")
        self.extra[email] = (password, "demo_" + str(abs(hash(email)) % 10**8), "registrar")
        return {"uid": self.extra[email][1], "email": email}


@st.cache_resource
def _build():
    import cv2
    store = MemoryStore()
    db = PacsDB(store, LocalFileStore(pathlib.Path(tempfile.mkdtemp(prefix="pacs_demo_"))))
    for email, (_, uid, role) in ACCOUNTS.items():
        store.set(f"users/{uid}", {"role": role, "email": email, "name": uid})
    t0, t1 = make_followup_pair()
    png = lambda a: cv2.imencode(".png", a)[1].tobytes()  # noqa: E731
    db.create_case("demo_registrar", "DEMO-001", "CT", "2026-12-01", "경과 비교 체험(합성 영상, 시점 2장)", source="합성 팬텀", license="자체 생성")
    db.add_image("demo_registrar", "DEMO-001", "followup_t0.png", png(t0))
    db.add_image("demo_registrar", "DEMO-001", "followup_t1.png", png(t1))
    db.create_case("demo_registrar", "DEMO-002", "CT", "2026-12-02", "배정 전 케이스(관리자 배정 체험)", source="합성 팬텀", license="자체 생성")
    db.add_image("demo_registrar", "DEMO-002", "followup_t0.png", png(t0))
    db.assign_case("demo_admin", "DEMO-001", "demo_reviewer")
    db.change_status("demo_reviewer", "DEMO-001", "in_review")      # DEMO-001 은 바로 처리·저장 체험 가능
    return db, DemoAuth()


db, auth = _build()
st.sidebar.warning("체험 모드: 저장은 메모리에만 되며 종료하면 사라집니다. 제출용이 아닙니다.")
if not st.session_state.get("uid"):
    st.info("체험 계정  ·  관리자 admin@demo.test / demo-admin-1234  ·  검토 reviewer@demo.test / demo-review-1234  ·  등록 registrar@demo.test / demo-regist-1234")
run_app(db, auth)
