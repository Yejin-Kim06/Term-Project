"""영상처리 화면 단독 실행 데모.   streamlit run app/streamlit_app.py

팀 통합 앱에서는 이 파일 대신 render_processing_page() 를 로그인 이후 화면에서 호출한다.
(데모에서는 로그인 대신 실행자 이름을 직접 입력한다. 실제 서비스는 Firebase Authentication 사용자 정보를 쓴다.)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

from app.followup_page import render_followup_page  # noqa: E402
from app.processing_page import render_processing_page  # noqa: E402

st.set_page_config(page_title="영상처리 · ROI 분석", layout="wide")
user = st.sidebar.text_input("실행자(데모용)", value="demo-user", key="demo_user")
if not user.strip():
    st.sidebar.error("실행자를 입력하세요.")
    st.stop()
case_id = st.sidebar.text_input("케이스 ID(선택)", value="", key="demo_case") or None
page = st.sidebar.radio("화면", ["영상처리 · ROI 분석", "경과 영상 비교"], key="demo_page")
st.sidebar.divider()
if page == "경과 영상 비교":
    render_followup_page(user=user, case_id=case_id)
else:
    render_processing_page(user=user, case_id=case_id)
