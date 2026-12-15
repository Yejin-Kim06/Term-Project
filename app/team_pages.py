"""팀 앱(로그인·케이스 화면) 에서 한 줄로 부르는 영상 도구 화면.

    from app.team_pages import render_case_image_tools
    render_case_image_tools(db, uid, case_id)      # db = build_pacs_db("data"), uid = 로그인한 사용자 uid

- 영상은 db.read_image 로 읽고, 처리 결과·비교 기록은 db.add_run 으로 저장한다.
- 권한·상태 검사는 PacsDB 가 한다. 이 화면은 저장이 안 되는 경우를 미리 안내만 한다(조회·미리보기는 가능).
"""
from __future__ import annotations

import streamlit as st

from app.followup_page import render_followup_page
from app.pacs_adapter import make_followup_saver, make_processing_saver, runs_to_records
from app.processing_page import render_processing_page
from app.viewer_page import render_image_viewer

try:
    from pacs_db import PacsError
except ImportError:  # pacs_db 가 경로에 없을 때도 이 모듈을 import 할 수 있게 한다
    PacsError = Exception

TOOLS = ("이미지 Viewer", "영상처리 · ROI 분석", "경과 영상 비교")
RESET_KEYS = ("ip_history", "fu_history")


def _img_label(img: dict) -> str:
    return f"{img['filename']} · {str(img.get('uploaded_at', ''))[:10]} · {img.get('width')}×{img.get('height')}"


def render_case_image_tools(db, uid: str, case_id: str) -> None:
    try:
        user, case = db.get_user(uid), db.get_case(uid, case_id)
        images = db.list_images(uid, case_id)
    except PacsError as e:
        st.error(str(e))
        return
    if not images:
        st.info("이 케이스에는 등록된 영상이 없습니다.")
        return

    can_save = user.role == "reviewer" and case.get("assigned_to") == user.uid and case.get("status") == "in_review"
    if not can_save:
        st.info("조회와 처리 미리보기는 가능하지만, 결과 저장은 배정된 검토 담당자가 '검토 중' 상태에서만 할 수 있습니다.")

    tool = st.radio("영상 도구", TOOLS, horizontal=True, key="tp_tool")
    who = user.email or user.uid
    if tool == TOOLS[0]:
        ctx = (case_id, tool)
    elif tool == TOOLS[1]:
        img = st.selectbox("영상", images, format_func=_img_label, key="tp_image")
        ctx = (case_id, tool, img["id"])
    else:
        if len(images) < 2:
            st.info("경과 비교에는 같은 케이스에 영상이 2개 이상 필요합니다.")
            return
        c1, c2 = st.columns(2)
        a = c1.selectbox("시점 A (이전)", images, index=0, format_func=_img_label, key="tp_image_a")
        b = c2.selectbox("시점 B (이후)", images, index=len(images) - 1, format_func=_img_label, key="tp_image_b")
        if a["id"] == b["id"]:
            st.warning("서로 다른 두 영상을 선택하세요.")
            return
        ctx = (case_id, tool, a["id"], b["id"])
    if st.session_state.get("tp_ctx") != ctx:      # 케이스·영상·도구가 바뀌면 이전 세션 이력을 비운다
        for k in RESET_KEYS:
            st.session_state.pop(k, None)
        st.session_state["tp_ctx"] = ctx

    try:
        if tool == TOOLS[0]:
            render_image_viewer(
                images=images,
                read_image=lambda image_id: db.read_image(uid, case_id, image_id),
                key_prefix=f"tp_viewer_{case_id}",
            )
        elif tool == TOOLS[1]:
            render_processing_page(user=who, case_id=case_id, image=(db.read_image(uid, case_id, img["id"]), img["filename"]),
                                   save_record=make_processing_saver(db, uid, case_id, img["id"]))
        else:
            prev = runs_to_records(db.list_runs(uid, case_id))
            render_followup_page(
                user=who, case_id=case_id,
                images=((db.read_image(uid, case_id, a["id"]), a["filename"], str(a.get("uploaded_at", ""))[:10] or "시점 A"),
                        (db.read_image(uid, case_id, b["id"]), b["filename"], str(b.get("uploaded_at", ""))[:10] or "시점 B")),
                previous_records=prev, save_record=make_followup_saver(db, uid, case_id, a["id"], b["id"]))
    except PacsError as e:
        st.error(str(e))
