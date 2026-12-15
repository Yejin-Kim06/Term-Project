"""팀 DB(pacs_db)에 연결된 실행형 앱: 로그인(Firebase Authentication) -> 케이스 목록 -> 영상 도구.

run_app(db, auth) 는 PacsDB 와 AuthClient 만 받으므로 실제 Firebase 없이 메모리 저장소로도 테스트할 수 있다.
실제 연결은 저장소 루트의 team_main.py 가 한다(환경 변수 FIREBASE_API_KEY, FIREBASE_SERVICE_ACCOUNT_JSON).

'검토 업무' 영역은 팀 공통 케이스 화면이 생기기 전까지 쓰는 임시 화면이다(배정, 검토 시작·보완·완료).
권한과 상태 전이 규칙은 모두 PacsDB 가 검사하며, 이 화면은 결과 메시지만 보여준다.
"""
from __future__ import annotations

import streamlit as st

from app.team_pages import render_case_image_tools

try:
    from pacs_db import ROLE_LABEL, STATUS_LABEL, AuthError, PacsError
except ImportError:  # pacs_db 가 없으면 team_main.py 에서 먼저 안내한다
    ROLE_LABEL, STATUS_LABEL, AuthError, PacsError = {}, {}, Exception, Exception


def _login_gate(db, auth) -> str | None:
    """로그인 상태면 uid 를 돌려주고, 아니면 로그인/가입 화면을 그리고 None."""
    if st.session_state.get("uid"):
        return st.session_state["uid"]
    st.title("교육용 웹 PACS")
    st.caption("교육용 모의 케이스 시스템입니다. 실제 환자 정보를 입력하지 마세요.")
    tab_in, tab_up = st.tabs(["로그인", "가입"])
    for tab, label, key in ((tab_in, "로그인", "in"), (tab_up, "가입", "up")):
        with tab, st.form(f"tp_form_{key}"):
            email = st.text_input("이메일", key=f"tp_email_{key}")
            password = st.text_input("비밀번호", type="password", key=f"tp_pw_{key}")
            if st.form_submit_button(label, key=f"tp_submit_{key}"):
                try:
                    account = auth.sign_in(email, password) if key == "in" else auth.sign_up(email, password)
                    db.ensure_profile(account["uid"], account["email"])
                    st.session_state["uid"] = account["uid"]
                    st.rerun()
                except (AuthError, PacsError) as e:
                    st.error(str(e))
    return None


def _work_panel(db, uid: str, case: dict) -> None:
    """임시 검토 업무 화면: 배정(관리), 검토 시작·보완 필요·리포트·완료(담당 검토자)."""
    user = db.get_user(uid)
    cid, status = case["id"], case["status"]
    with st.expander("검토 업무 (임시 화면)"):
        try:
            if user.role == "admin" and status in ("received", "assigned"):
                reviewers = db.list_users(uid, role="reviewer")
                if reviewers:
                    pick = st.selectbox("검토 담당자 배정", reviewers, format_func=lambda u: u.get("email") or u["id"], key="tp_assign_pick")
                    if st.button("배정", key="tp_assign"):
                        db.assign_case(uid, cid, pick["id"])
                        st.rerun()
                else:
                    st.caption("배정할 검토 담당자가 없습니다. 관리자가 사용자 역할을 reviewer 로 지정해야 합니다.")
            if user.role == "reviewer" and case.get("assigned_to") == uid:
                if status == "assigned" and st.button("검토 시작", key="tp_start"):
                    db.change_status(uid, cid, "in_review")
                    st.rerun()
                if status == "in_review":
                    report = st.text_area("검토 리포트(완료하려면 필요)", key="tp_report")
                    c1, c2 = st.columns(2)
                    if c1.button("리포트 저장 후 완료", key="tp_done"):
                        if not report.strip():
                            st.error("리포트 내용을 입력하세요.")
                        else:
                            db.add_note(uid, cid, report, kind="report")
                            db.change_status(uid, cid, "done")
                            st.rerun()
                    reason = c2.text_input("보완 필요 사유", key="tp_reason")
                    if c2.button("보완 필요로 변경", key="tp_rework"):
                        db.change_status(uid, cid, "needs_rework", reason=reason)
                        st.rerun()
                if status == "needs_rework" and st.button("검토 재개", key="tp_resume"):
                    db.change_status(uid, cid, "in_review")
                    st.rerun()
            if user.role == "admin" and status == "done":
                why = st.text_input("재검토 사유", key="tp_rereview_reason")
                if st.button("재검토로 되돌리기", key="tp_rereview"):
                    db.change_status(uid, cid, "in_review", reason=why)
                    st.rerun()
        except PacsError as e:
            st.error(str(e))
        notes = db.list_notes(uid, cid)
        if notes:
            st.markdown("**메모·리포트**")
            for n in notes:
                st.caption(f"[{n.get('kind')}] {n.get('author')} · {str(n.get('created_at', ''))[:16]}")
                st.write(n.get("text", ""))


def run_app(db, auth) -> None:
    uid = _login_gate(db, auth)
    if uid is None:
        return
    try:
        user = db.get_user(uid)
    except PacsError as e:
        st.error(str(e))
        st.session_state.pop("uid", None)
        return
    sb = st.sidebar
    sb.markdown(f"**{user.email or user.uid}**")
    sb.caption(ROLE_LABEL.get(user.role, user.role))
    if sb.button("로그아웃", key="tp_logout"):
        for k in list(st.session_state.keys()):
            del st.session_state[k]
        st.rerun()
    sb.divider()

    st.title("교육용 웹 PACS")
    try:
        status_options = [None] + list(STATUS_LABEL)
        c1, c2 = st.columns([1, 2])
        status = c1.selectbox("상태", status_options, format_func=lambda s: "전체" if s is None else STATUS_LABEL[s], key="tp_status")
        text = c2.text_input("검색(케이스 번호·설명)", key="tp_text")
        cases = db.list_cases(uid, status=status, text=text)
        if not cases:
            st.info("볼 수 있는 케이스가 없습니다. (등록 담당자는 본인 케이스, 검토 담당자는 배정된 케이스만 보입니다.)")
            return
        case = st.selectbox("케이스", cases, key="tp_case", format_func=lambda c: (
            f"{c['case_no']} · {STATUS_LABEL.get(c['status'], c['status'])} · {c.get('exam_type', '')} · {c.get('exam_date', '')}"))
        st.caption(f"{case.get('description') or '설명 없음'} · 출처: {case.get('source') or '—'} · 라이선스: {case.get('license') or '—'}")
        case = db.get_case(uid, case["id"])
        _work_panel(db, uid, case)
        st.divider()
        render_case_image_tools(db, uid, case["id"])
    except PacsError as e:
        st.error(str(e))
