"""이미지 뷰어: DICOM 불러오기, 원본 보기(Window/Level·확대·이동·초기화), 나란히 보기, 경과 비교, AI 분석.

영상 받는 방법
  - 팀원 services 폴더가 있으면: get_image_list(), download_dicom(storage_path)로 팀 데이터를 사용
  - 없으면: 사이드바에서 DICOM/PNG/JPEG 파일을 직접 올려서 사용
경과 비교 계산·화면은 영상처리 담당의 render_followup_page()를 그대로 호출한다.
"""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # 저장소 최상위(app/, imageproc/)를 찾기 위해

from app.followup_page import render_followup_page   # 영상처리 담당 코드
from viewer_utils import ai_predict, apply_window, auto_window, load_dicom, zoom

st.set_page_config(page_title="이미지 뷰어", layout="wide")
st.title("이미지 뷰어")


try:                                                              # 팀원 services가 있는지 확인
    from services.firestore_service import get_image_list
    from services.storage_service import download_dicom
    USE_SERVICES = True
except ImportError:
    USE_SERVICES = False


@st.cache_data
def get_dicom(path):
    # 위젯을 바꿀 때마다 다시 내려받지 않도록 저장해 둔다
    return download_dicom(path)


@st.cache_resource
def get_model():
    import torchxrayvision as xrv
    return xrv.models.DenseNet(weights="densenet121-res224-chex")


# ---------------- 영상 고르기 ----------------
# data: {파일 이름: 영상 바이트}
if USE_SERVICES:
    images = get_image_list()
    patients = sorted(set(i["patient_id"] for i in images))
    patient = st.selectbox("환자 ID", patients)
    files = [i for i in images if i["patient_id"] == patient]
    data = {i["file_name"]: get_dicom(i["storage_path"]) for i in files}
else:
    patient = "업로드"
    uploads = st.sidebar.file_uploader("영상 올리기 (같은 환자 1~2장)", type=["dcm", "png", "jpg", "jpeg"],
                                       accept_multiple_files=True)
    if not uploads:
        st.info("팀 services가 없어 직접 올린 영상을 사용합니다. 왼쪽에서 DICOM/PNG/JPEG 파일을 올리세요.")
        st.stop()
    data = {u.name: u.getvalue() for u in uploads}

names = list(data)
current_name = st.selectbox("현재 영상", names, index=len(names) - 1)
current_bytes = data[current_name]
current, info = load_dicom(current_bytes)
invert = info["반전(MONOCHROME1)"]

menu = st.sidebar.radio("화면", ["원본 보기", "나란히 보기", "경과 비교", "AI 분석"])

# ---------------- 표시 설정 (원본·나란히 보기에서 사용) ----------------
center0, width0 = auto_window(current)


def reset():
    st.session_state["level"] = center0
    st.session_state["width"] = width0
    st.session_state["zoom"] = 1.0
    st.session_state["x"] = 50
    st.session_state["y"] = 50


if st.session_state.get("shown") != current_name:   # 처음 열거나 다른 영상을 고르면 표시 설정 초기화
    reset()
    st.session_state["shown"] = current_name

if menu in ("원본 보기", "나란히 보기"):
    low, high = float(current.min()), float(current.max())
    st.sidebar.header("표시 설정")
    level = st.sidebar.slider("Level (중심)", low, high, key="level")
    width = st.sidebar.slider("Width (폭)", 1.0, high - low + 1, key="width")
    scale = st.sidebar.slider("확대 배율", 1.0, 8.0, step=0.5, key="zoom")
    x = st.sidebar.slider("가로 위치 (%)", 0, 100, key="x")
    y = st.sidebar.slider("세로 위치 (%)", 0, 100, key="y")
    st.sidebar.button("화면 초기화", on_click=reset)
    view = apply_window(current, level, width, invert)

others = [n for n in names if n != current_name]

# ---------------- 원본 보기 ----------------
if menu == "원본 보기":
    left, right = st.columns([3, 1])
    left.image(zoom(view, scale, x / 100, y / 100), caption=current_name, width="stretch")
    right.write(info)

# ---------------- 나란히 보기 ----------------
elif menu == "나란히 보기":
    if not others:
        st.info("이 환자는 영상이 1장뿐이라 비교할 수 없습니다.")
    else:
        prior_name = st.selectbox("비교할 영상", others)
        prior, prior_info = load_dicom(data[prior_name])
        prior_view = apply_window(prior, *auto_window(prior), prior_info["반전(MONOCHROME1)"])
        a, b = st.columns(2)
        a.image(zoom(prior_view, scale, x / 100, y / 100), caption=f"{prior_name} ({prior_info['검사일']})", width="stretch")
        b.image(zoom(view, scale, x / 100, y / 100), caption=f"{current_name} ({info['검사일']})", width="stretch")

# ---------------- 경과 비교 (영상처리 담당 코드 호출) ----------------
elif menu == "경과 비교":
    if not others:
        st.info("이 환자는 영상이 1장뿐이라 비교할 수 없습니다.")
    else:
        prior_name = st.selectbox("비교할 영상", others)
        prior_bytes = data[prior_name]
        prior_date = load_dicom(prior_bytes)[1]["검사일"]
        a = (prior_bytes, prior_name, prior_date)
        b = (current_bytes, current_name, info["검사일"])
        if prior_date > info["검사일"]:          # 검사일이 빠른 쪽을 A(이전)로
            a, b = b, a
        render_followup_page(user=st.session_state.get("user_email", "viewer"), case_id=patient, images=(a, b))

# ---------------- AI 분석 ----------------
else:
    st.write("모델: TorchXRayVision DenseNet-121 (CheXpert로 사전학습, 직접 학습하지 않음)")
    st.image(apply_window(current, center0, width0, invert), caption=current_name, width=400)
    if st.button("AI 분석 실행"):
        scores = ai_predict(get_model(), apply_window(current, center0, width0, invert))
        for name in ["Pneumonia", "Lung Opacity", "Consolidation"]:
            st.metric(name, f"{scores[name]:.3f}", "의심" if scores[name] >= 0.5 else "기준 미만")
        st.caption("0.5 이상이면 '의심'으로 표시합니다. 진단 결과가 아닙니다.")
