"""팀 PACS 케이스에 연결해 사용하는 이미지 Viewer 화면."""
from __future__ import annotations

import streamlit as st

from app.viewer_utils import ai_predict, apply_window, auto_window, load_dicom, zoom


@st.cache_resource(show_spinner=False)
def _load_ai_model():
    import torchxrayvision as xrv
    return xrv.models.DenseNet(weights="densenet121-res224-chex")


def _label(image: dict) -> str:
    date = str(image.get("uploaded_at", ""))[:10]
    return f"{image.get('filename', '영상')} · {date} · {image.get('width', '?')}×{image.get('height', '?')}"


def render_image_viewer(images: list[dict], read_image, key_prefix: str = "tp_viewer") -> None:
    """images는 db.list_images 결과, read_image(id)는 원본 bytes를 반환한다."""
    if not images:
        st.info("표시할 영상이 없습니다.")
        return

    current_meta = st.selectbox("Viewer 영상", images, format_func=_label, key=f"{key_prefix}_current")
    try:
        current_bytes = read_image(current_meta["id"])
        current, info = load_dicom(current_bytes)
    except Exception as exc:
        st.error(f"영상을 불러오지 못했습니다: {exc}")
        return

    menu = st.radio("Viewer 기능", ["원본 보기", "나란히 보기", "AI 분석"], horizontal=True,
                    key=f"{key_prefix}_mode")
    center0, width0 = auto_window(current)
    state_key = f"{key_prefix}_shown"
    if st.session_state.get(state_key) != current_meta["id"]:
        st.session_state[f"{key_prefix}_level"] = center0
        st.session_state[f"{key_prefix}_width"] = width0
        st.session_state[f"{key_prefix}_zoom"] = 1.0
        st.session_state[f"{key_prefix}_x"] = 50
        st.session_state[f"{key_prefix}_y"] = 50
        st.session_state[state_key] = current_meta["id"]

    if menu in ("원본 보기", "나란히 보기"):
        low, high = float(current.min()), float(current.max())
        if high <= low:
            high = low + 1.0
        st.sidebar.subheader("Viewer 표시 설정")
        level = st.sidebar.slider("Level (중심)", low, high, key=f"{key_prefix}_level")
        width = st.sidebar.slider("Width (폭)", 1.0, max(high - low + 1, 1.0),
                                  key=f"{key_prefix}_width")
        scale = st.sidebar.slider("확대 배율", 1.0, 8.0, step=0.5, key=f"{key_prefix}_zoom")
        x = st.sidebar.slider("가로 위치 (%)", 0, 100, key=f"{key_prefix}_x")
        y = st.sidebar.slider("세로 위치 (%)", 0, 100, key=f"{key_prefix}_y")
        if st.sidebar.button("Viewer 화면 초기화", key=f"{key_prefix}_reset"):
            st.session_state[f"{key_prefix}_level"] = center0
            st.session_state[f"{key_prefix}_width"] = width0
            st.session_state[f"{key_prefix}_zoom"] = 1.0
            st.session_state[f"{key_prefix}_x"] = 50
            st.session_state[f"{key_prefix}_y"] = 50
            st.rerun()
        view = apply_window(current, level, width, info["반전(MONOCHROME1)"])

    if menu == "원본 보기":
        left, right = st.columns([3, 1])
        left.image(zoom(view, scale, x / 100, y / 100), caption=current_meta.get("filename", "영상"),
                   use_container_width=True)
        right.write(info)
    elif menu == "나란히 보기":
        others = [item for item in images if item["id"] != current_meta["id"]]
        if not others:
            st.info("나란히 비교하려면 같은 케이스에 영상이 2개 이상 필요합니다.")
            return
        prior_meta = st.selectbox("비교할 영상", others, format_func=_label, key=f"{key_prefix}_prior")
        try:
            prior, prior_info = load_dicom(read_image(prior_meta["id"]))
            prior_view = apply_window(prior, *auto_window(prior), prior_info["반전(MONOCHROME1)"])
        except Exception as exc:
            st.error(f"비교 영상을 불러오지 못했습니다: {exc}")
            return
        a, b = st.columns(2)
        a.image(prior_view, caption=f"이전: {prior_meta.get('filename', '')}", use_container_width=True)
        b.image(zoom(view, scale, x / 100, y / 100), caption=f"현재: {current_meta.get('filename', '')}",
                use_container_width=True)
        with st.expander("비교 영상 정보"):
            st.write({"이전 영상": prior_info, "현재 영상": info})
    else:
        st.write("모델: TorchXRayVision DenseNet-121 (사전학습 모델)")
        st.image(apply_window(current, center0, width0, info["반전(MONOCHROME1)"]),
                 caption=current_meta.get("filename", "영상"), width=400)
        if st.button("AI 분석 실행", key=f"{key_prefix}_ai_run"):
            try:
                with st.spinner("AI 모델 분석 중..."):
                    scores = ai_predict(_load_ai_model(), apply_window(current, center0, width0,
                                                                       info["반전(MONOCHROME1)"]))
                for name in ("Pneumonia", "Lung Opacity", "Consolidation"):
                    if name in scores:
                        st.metric(name, f"{scores[name]:.3f}", "의심" if scores[name] >= 0.5 else "기준 미만")
                    else:
                        st.info(f"모델 출력에 {name} 항목이 없습니다.")
                st.caption("AI 점수는 교육·참고용이며 의료 진단 결과가 아닙니다.")
            except ImportError:
                st.error("AI 분석 패키지가 설치되지 않았습니다. requirements-ai.txt를 설치해야 합니다.")
            except Exception as exc:
                st.error(f"AI 분석에 실패했습니다: {type(exc).__name__}: {exc}")
