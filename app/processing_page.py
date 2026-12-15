"""영상처리 화면(Streamlit). 팀 앱에서는 로그인 후 아래처럼 호출한다.

    from app.processing_page import render_processing_page
    render_processing_page(user=st.session_state["user_email"], case_id=selected_case_id,
                           image=(bytes, filename),            # 케이스에서 고른 영상(없으면 업로드/샘플)
                           save_record=firestore_save_fn)      # dict 1건 저장 함수. result_png 인자를 받으면 결과 영상 PNG 바이트도 전달

save_record 를 넘기지 않으면 세션 안에서만 이력을 보관하고 JSON 으로 내려받을 수 있다.
"""
from __future__ import annotations

import pathlib
from typing import Callable

import cv2
import numpy as np
import pandas as pd
import streamlit as st

from app._compat import call_save_record
from imageproc.algorithms import (CATEGORY_LABELS, ParameterError, apply_algorithm, get_algorithm,
                                  list_algorithms, validate_params)
from imageproc.compare import (INTERPRETATION_NOTE, compare_algorithms, difference_image, parameter_sweep)
from imageproc.histogram import plot_histograms
from imageproc.io import ImageLoadError, LoadedImage, load_image
from imageproc.report import build_report, make_record
from imageproc.roi import ROI, ROIError, draw_roi, roi_stats

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "samples"


def _param_widgets(algo) -> dict:
    """ParamSpec 으로 설정값 위젯을 사이드바에 만든다(설정값 조절)."""
    sb = st.sidebar
    params = {}
    for s in algo.params:
        key = f"p_{algo.key}_{s.name}"
        if s.kind == "bool":
            params[s.name] = sb.checkbox(s.label, value=bool(s.default), key=key, help=s.help or None)
        elif s.kind == "int":
            params[s.name] = sb.slider(s.label, int(s.min), int(s.max), int(s.default), int(s.step or 1), key=key, help=s.help or None)
        else:
            params[s.name] = sb.slider(s.label, float(s.min), float(s.max), float(s.default), float(s.step or 0.1), key=key, help=s.help or None)
    return params


def _snap(spec, v):
    v = int(round(v)) if spec.kind == "int" else float(round(v, 3))
    if spec.odd and v % 2 == 0:
        v += 1
    return min(v, spec.max) if not (spec.odd and v > spec.max) else v - 2


def _select_image(image) -> LoadedImage | None:
    if image is not None:
        data, name = image
        return load_image(data, name)
    src = st.sidebar.radio("영상 선택", ["샘플(모의 케이스)", "파일 업로드"], key="ip_source")
    if src == "파일 업로드":
        up = st.sidebar.file_uploader("PNG / JPEG / DICOM", type=["png", "jpg", "jpeg", "dcm"], key="ip_upload")
        if up is None:
            st.info("왼쪽에서 영상을 업로드하거나 샘플을 선택하세요.")
            return None
        frame = st.sidebar.number_input("프레임(멀티프레임 DICOM)", 0, 10_000, 0, key="ip_frame") if up.name.lower().endswith(".dcm") else 0
        return load_image(up.getvalue(), up.name, frame=int(frame))
    files = sorted(SAMPLES.glob("*.png"))
    if not files:
        st.warning("samples/ 가 비어 있습니다. `python scripts/make_samples.py` 를 실행하세요.")
        return None
    default = next((i for i, f in enumerate(files) if f.stem == "phantom_normal"), 0)
    pick = st.sidebar.selectbox("샘플", files, index=default, format_func=lambda p: p.stem, key="ip_sample")
    return load_image(pick.read_bytes(), pick.name)


def render_processing_page(user: str, case_id: str | None = None, image: tuple[bytes, str] | None = None,
                           save_record: Callable[[dict], None] | None = None) -> None:
    st.header("영상처리 · ROI 분석")
    st.caption("교육용 모의 케이스 결과입니다. 실제 진단이나 임상 성능을 입증하지 않습니다.")
    hist_key = "ip_history"
    st.session_state.setdefault(hist_key, [])

    try:
        loaded = _select_image(image)
    except ImageLoadError as e:
        st.error(f"영상을 열 수 없습니다: {e}")
        return
    if loaded is None:
        return
    orig = loaded.pixels
    H, W = orig.shape[:2]
    st.sidebar.caption(f"{loaded.filename} · {loaded.source_format.upper()} · {W}×{H} · SHA {loaded.sha256[:10]}…")

    # ---- 알고리즘 / 설정값
    st.sidebar.subheader("알고리즘")
    algos = list_algorithms()
    algo = st.sidebar.selectbox("처리 방법", algos, format_func=lambda a: f"[{CATEGORY_LABELS[a.category]}] {a.label}", key="ip_algo")
    st.sidebar.caption(algo.purpose)
    params = _param_widgets(algo)

    # ---- ROI
    st.sidebar.subheader("관심 영역(ROI)")
    roi = None
    if st.sidebar.checkbox("ROI 사용", value=True, key="ip_roi_on"):
        x = st.sidebar.slider("x", 0, W - 1, min(round(W * 0.578), W - 2), key="ip_roi_x")
        y = st.sidebar.slider("y", 0, H - 1, min(round(H * 0.383), H - 2), key="ip_roi_y")
        w = st.sidebar.slider("너비", 1, max(W - x, 1), min(44, W - x), key="ip_roi_w")
        h = st.sidebar.slider("높이", 1, max(H - y, 1), min(44, H - y), key="ip_roi_h")
        roi = ROI(x, y, w, h)
        try:
            roi.validate(orig.shape)
        except ROIError as e:
            st.error(str(e))
            return

    try:
        result = apply_algorithm(algo.key, orig, params)
    except ParameterError as e:
        st.error(f"처리 실패: {e}")
        return
    proc = result.image

    t_res, t_stat, t_hist, t_cmp, t_rep = st.tabs(["결과 비교", "ROI 통계", "히스토그램", "알고리즘·설정값 비교", "리포트·이력"])

    with t_res:
        show_diff = st.toggle("차이 영상 보기", key="ip_diff")
        c1, c2 = st.columns(2)
        c1.image(draw_roi(orig, roi)[..., ::-1], caption="원본(변경 없이 보존)", use_container_width=True)
        c2.image(draw_roi(proc, roi)[..., ::-1], caption=f"처리 결과 · {algo.label}", use_container_width=True)
        if show_diff:
            st.image(difference_image(orig, proc), caption="|원본 − 처리| (정규화)", width=360)
        if result.extras:
            st.caption("추가 결과: " + ", ".join(f"{k} = {v:.1f}" for k, v in result.extras.items()))

    with t_stat:
        sb, sa = roi_stats(orig, roi), roi_stats(proc, roi)
        st.caption("대상: " + (f"ROI x={roi.x}, y={roi.y}, w={roi.w}, h={roi.h} ({roi.area} px)" if roi else f"전체 영상 ({W * H} px)"))
        df = pd.DataFrame({"처리 전": [sb[k] for k in ("mean", "std", "variance", "min", "max", "median")],
                           "처리 후": [sa[k] for k in ("mean", "std", "variance", "min", "max", "median")]},
                          index=["평균", "표준편차", "분산", "최소", "최대", "중앙값"])
        st.dataframe(df.style.format("{:.2f}"), use_container_width=True)

    with t_hist:
        cum = st.checkbox("누적 분포", key="ip_cum")
        scope = st.radio("범위", ["ROI", "전체 영상"] if roi else ["전체 영상"], horizontal=True, key="ip_hscope")
        fig = plot_histograms({"Original": orig, algo.key: proc}, roi if scope == "ROI" else None, cumulative=cum)
        st.pyplot(fig)
        import matplotlib.pyplot as plt
        plt.close(fig)

    with t_cmp:
        st.markdown("**여러 알고리즘을 같은 원본·ROI 기준으로 비교**")
        picks = st.multiselect("비교할 알고리즘(기본 설정값)", [a.key for a in algos], default=["clahe", "gaussian", "median", "otsu"],
                               format_func=lambda k: get_algorithm(k).label, key="ip_cmp_picks")
        if picks:
            rows = compare_algorithms(orig, [(k, None) for k in picks], roi)
            ok = [r for r in rows if not r["error"]]
            if ok:
                st.dataframe(pd.DataFrame([{"알고리즘": r["label"], "PSNR(dB)": r["psnr_db"], "SSIM": r["ssim"],
                                            "엔트로피": r["entropy_proc"], "선명도": r["sharpness_proc"],
                                            "평균": r["mean_proc"], "표준편차": r["std_proc"]} for r in ok]).set_index("알고리즘"),
                             use_container_width=True)
            for r in rows:
                if r["error"]:
                    st.warning(f"{r['algorithm']}: {r['error']}")
        st.caption(INTERPRETATION_NOTE)
        st.divider()
        st.markdown(f"**설정값 변화 비교 — {algo.label}**")
        numeric = [s for s in algo.params if s.kind != "bool"]
        if numeric:
            spec = st.selectbox("바꿀 설정값", numeric, format_func=lambda s: s.label, key="ip_sweep_param")
            vals = sorted({_snap(spec, v) for v in np.linspace(spec.min, spec.max, 5)})
            rows = parameter_sweep(orig, algo.key, spec.name, vals, {k: v for k, v in params.items() if k != spec.name}, roi)
            ok = [r for r in rows if not r["error"]]
            if ok:
                sdf = pd.DataFrame([{spec.label: r["swept_value"], "PSNR(dB)": r["psnr_db"], "SSIM": r["ssim"],
                                     "엔트로피": r["entropy_proc"], "선명도": r["sharpness_proc"]} for r in ok]).set_index(spec.label).round(3)
                st.dataframe(sdf, use_container_width=True)
                st.line_chart(sdf[["SSIM"]])
        else:
            st.caption("이 알고리즘은 조절할 설정값이 없습니다.")

    with t_rep:
        notes = st.text_area("검토 메모", key="ip_notes", placeholder="처리 목적, 관찰 내용 등")
        if st.button("처리 결과 이력 저장", type="primary", key="ip_save"):
            rec = make_record(orig, result, image_sha256=loaded.sha256, image_filename=loaded.filename,
                              created_by=user, roi=roi, case_id=case_id, notes=notes)
            fp = (rec.image_sha256, rec.algorithm, str(sorted(rec.params.items())), str(rec.roi), rec.result_sha256, rec.notes)
            if any(h["fp"] == fp for h in st.session_state[hist_key]):
                st.warning("같은 영상·설정·ROI·메모의 기록이 이미 저장되어 있어 중복 저장하지 않았습니다.")
            else:
                try:
                    if save_record is not None:
                        call_save_record(save_record, rec.to_firestore_dict(), cv2.imencode(".png", proc)[1].tobytes())
                    st.session_state[hist_key].append({"fp": fp, "record": rec.to_firestore_dict()})
                    st.success("이력을 저장했습니다.")
                except Exception as e:   # DB 저장 실패 시 결과/기록 불일치 방지: 이력에 넣지 않고 알림
                    st.error(f"저장에 실패했습니다. 기록은 남기지 않았습니다. ({type(e).__name__}: {e})")
        # 현재 설정 기준 리포트(저장과 별개로 내려받기)
        preview = make_record(orig, result, image_sha256=loaded.sha256, image_filename=loaded.filename,
                              created_by=user, roi=roi, case_id=case_id, notes=notes)
        rep = build_report(orig, result, preview, roi)
        d1, d2, d3 = st.columns(3)
        d1.download_button("HTML 리포트", rep.html, "imageproc_report.html", "text/html", key="dl_html")
        d2.download_button("Markdown 리포트", rep.markdown, "imageproc_report.md", "text/markdown", key="dl_md")
        d3.download_button("JSON 기록", rep.json, "imageproc_record.json", "application/json", key="dl_json")
        with st.expander("리포트 미리보기"):
            st.markdown(rep.markdown)
        st.markdown("**이 세션의 처리 이력**")
        hist = [h["record"] for h in st.session_state[hist_key]]
        if hist:
            st.dataframe(pd.DataFrame([{"시각(UTC)": r["created_at"], "영상": r["image_filename"], "알고리즘": r["algorithm_label"],
                                        "설정값": str(r["params"]), "ROI": str(r["roi"]) if r["roi"] else "전체", "실행자": r["created_by"]}
                                       for r in reversed(hist)]), use_container_width=True, hide_index=True)
        else:
            st.caption("아직 저장된 이력이 없습니다.")
