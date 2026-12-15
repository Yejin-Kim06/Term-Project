"""경과 영상 비교 화면(Streamlit) - 같은 케이스의 두 시점 영상을 같은 ROI·설정으로 비교한다.

팀 앱에서 호출:
    from app.followup_page import render_followup_page
    render_followup_page(user=st.session_state["user_email"], case_id=case_id,
                         images=((bytes_a, name_a, "2026-10-01"), (bytes_b, name_b, "2026-11-01")),   # 케이스의 시점 영상 2개
                         previous_records=firestore_records_for_case,   # 이전 처리/비교 기록 dict 리스트(선택)
                         save_record=firestore_save_fn)                 # dict 1건 저장 함수(선택)
images 를 넘기지 않으면 사이드바에서 샘플/업로드로 두 영상을 고른다.
"""
from __future__ import annotations

import pathlib
from typing import Callable

import pandas as pd
import streamlit as st

from app._compat import call_save_record
from imageproc.algorithms import CATEGORY_LABELS, get_algorithm, list_algorithms
from imageproc.compare import INTERPRETATION_NOTE
from imageproc.followup import (ALIGN_MODES, FOLLOWUP_NOTE, FollowupError, build_followup_report, compare_timepoints,
                                make_followup_record, restore_settings)
from imageproc.histogram import plot_histograms
from imageproc.io import ImageLoadError, load_image
from imageproc.roi import ROI, draw_roi

SAMPLES = pathlib.Path(__file__).resolve().parents[1] / "samples"
NONE = "(처리 없음)"
ALIGN_LABELS = {"none": "없음(크기가 같아야 함)", "resize": "크기 맞춤", "translate": "이동 보정(위상 상관)"}
HIST = "fu_history"


def _pick_image(side: str, default_stem: str, label_default: str):
    sb = st.sidebar
    sb.markdown(f"**시점 {side}**")
    src = sb.radio(f"{side} 영상", ["샘플", "업로드"], horizontal=True, key=f"fu_src_{side}", label_visibility="collapsed")
    label = sb.text_input(f"{side} 날짜/라벨", value=label_default, key=f"fu_label_{side}")
    if src == "업로드":
        up = sb.file_uploader(f"{side} (PNG/JPEG/DICOM)", type=["png", "jpg", "jpeg", "dcm"], key=f"fu_up_{side}")
        if up is None:
            return None
        return load_image(up.getvalue(), up.name), label
    files = sorted(SAMPLES.glob("*.png"))
    if not files:
        return None
    idx = next((i for i, f in enumerate(files) if f.stem == default_stem), 0)
    pick = sb.selectbox(f"{side} 샘플", files, index=idx, format_func=lambda p: p.stem, key=f"fu_sample_{side}")
    return load_image(pick.read_bytes(), pick.name), label


def _apply_previous(rec: dict) -> None:
    """콜백: 이전 기록의 알고리즘·설정값·ROI 를 위젯 상태에 반영한다(렌더 전에 실행됨)."""
    ss = st.session_state
    try:
        s = restore_settings(rec)
        if s["roi"] is not None:
            W, H = ss.get("fu_dims", (None, None))
            if W is None:
                raise FollowupError("영상을 먼저 선택하세요.")
            s["roi"].validate((H, W))
    except FollowupError as e:
        ss["fu_msg"] = ("error", str(e))
        return
    ss["fu_algo"] = s["algorithm"] or NONE
    for k, v in s["params"].items():
        ss[f"fu_p_{s['algorithm']}_{k}"] = v
    if s["roi"] is not None:
        ss.update(fu_roi_on=True, fu_roi_x=s["roi"].x, fu_roi_y=s["roi"].y, fu_roi_w=s["roi"].w, fu_roi_h=s["roi"].h)
    else:
        ss["fu_roi_on"] = False
    ss["fu_msg"] = ("success", "이전 설정을 불러왔습니다.")


def render_followup_page(user: str, case_id: str | None = None, images=None, previous_records: list[dict] | None = None,
                         save_record: Callable[[dict], None] | None = None) -> None:
    st.header("경과 영상 비교")
    st.caption("같은 케이스의 두 시점 영상을 같은 ROI·같은 처리 설정으로 비교합니다. 교육용 모의 케이스 결과이며 진단 근거가 아닙니다.")
    ss = st.session_state
    ss.setdefault(HIST, [])

    try:
        if images is not None:
            (da, na, la), (db, nb, lb) = images
            pa, pb = (load_image(da, na), la), (load_image(db, nb), lb)
        else:
            pa, pb = _pick_image("A", "followup_t0", "시점 A (이전)"), _pick_image("B", "followup_t1", "시점 B (이후)")
    except ImageLoadError as e:
        st.error(f"영상을 열 수 없습니다: {e}")
        return
    if pa is None or pb is None:
        st.info("두 시점의 영상을 선택하세요.")
        return
    (ia, label_a), (ib, label_b) = pa, pb
    H, W = ia.pixels.shape[:2]
    ss["fu_dims"] = (W, H)

    sb = st.sidebar
    sb.divider()
    align = sb.radio("두 영상 정렬", ALIGN_MODES, format_func=ALIGN_LABELS.get, key="fu_align")
    algos = list_algorithms()
    choice = sb.selectbox("공통 처리", [NONE] + [a.key for a in algos], key="fu_algo",
                          format_func=lambda k: k if k == NONE else f"[{CATEGORY_LABELS[get_algorithm(k).category]}] {get_algorithm(k).label}")
    algorithm, params = (None, {}) if choice == NONE else (choice, {})
    if algorithm:
        for s in get_algorithm(algorithm).params:
            key = f"fu_p_{algorithm}_{s.name}"
            if s.kind == "bool":
                params[s.name] = sb.checkbox(s.label, value=bool(s.default), key=key)
            elif s.kind == "int":
                params[s.name] = sb.slider(s.label, int(s.min), int(s.max), int(s.default), int(s.step or 1), key=key)
            else:
                params[s.name] = sb.slider(s.label, float(s.min), float(s.max), float(s.default), float(s.step or 0.1), key=key)
    roi = None
    if sb.checkbox("ROI 사용", value=True, key="fu_roi_on"):
        x = sb.slider("x", 0, W - 1, min(round(W * 0.53), W - 2), key="fu_roi_x")
        y = sb.slider("y", 0, H - 1, min(round(H * 0.336), H - 2), key="fu_roi_y")
        w = sb.slider("너비", 1, max(W - x, 1), min(68, W - x), key="fu_roi_w")
        h = sb.slider("높이", 1, max(H - y, 1), min(68, H - y), key="fu_roi_h")
        roi = ROI(x, y, w, h)
    thr = sb.slider("변화 판단 기준 |A−B| >", 1, 100, 25, key="fu_thr")
    spacing = sb.number_input("화소 간격(mm, 0=미사용)", 0.0, 10.0, 0.0, 0.05, key="fu_spacing")

    kind, text = ss.pop("fu_msg", (None, None))
    if kind:
        getattr(st, kind)(text)
    try:
        res = compare_timepoints(ia.pixels, ib.pixels, algorithm=algorithm, params=params, roi=roi, align=align,
                                 change_threshold=thr, pixel_spacing_mm=spacing or None)
    except FollowupError as e:
        st.error(f"비교할 수 없습니다: {e}")
        return
    for w_ in res.warnings:
        st.warning(w_)

    t_img, t_sum, t_hist, t_prev, t_rep = st.tabs(["A / B / 차이", "변화 요약", "히스토그램", "이전 설정 불러오기", "기록·리포트"])
    with t_img:
        c1, c2, c3 = st.columns(3)
        c1.image(draw_roi(res.a, roi)[..., ::-1], caption=f"A · {label_a}", use_container_width=True)
        c2.image(draw_roi(res.b, roi)[..., ::-1], caption=f"B · {label_b}", use_container_width=True)
        c3.image(draw_roi(res.diff, roi)[..., ::-1], caption="|A − B| (정규화)", use_container_width=True)
        if res.align.get("shift_xy"):
            st.caption(f"이동 보정: x={res.align['shift_xy'][0]}px, y={res.align['shift_xy'][1]}px 만큼 B 를 옮겼습니다.")
    with t_sum:
        d = res.delta
        m1, m2, m3 = st.columns(3)
        m1.metric("평균 밝기 변화 (B−A)", f"{d['mean_diff']:+.1f}", None if d["mean_pct"] is None else f"{d['mean_pct']:+.1f}%", delta_color="off")
        m2.metric("밝은 영역 면적 변화", f"{int(d['area_diff_px']):+d} px", None if d["area_ratio"] is None else f"{d['area_ratio']:.2f}배", delta_color="off")
        m3.metric("변화 화소 비율", f"{res.change_fraction * 100:.1f}%")
        if "area_a_mm2" in d:
            st.caption(f"면적: A {d['area_a_mm2']:.1f} mm² → B {d['area_b_mm2']:.1f} mm²")
        st.dataframe(pd.DataFrame({"A": [res.stats_a[k] for k in ("mean", "std", "min", "max", "median")] + [res.area_a["area_px"]],
                                   "B": [res.stats_b[k] for k in ("mean", "std", "min", "max", "median")] + [res.area_b["area_px"]]},
                                  index=["평균", "표준편차", "최소", "최대", "중앙값", "밝은 영역 면적(px)"]).round(2), use_container_width=True)
        st.caption(f"유사도: SSIM {res.metrics['ssim'] if res.metrics['ssim'] is None else round(res.metrics['ssim'], 3)}"
                   f" · PSNR {'동일' if res.metrics['psnr_db'] is None else round(res.metrics['psnr_db'], 2)} dB")
        st.info(FOLLOWUP_NOTE)
        st.caption(INTERPRETATION_NOTE)
    with t_hist:
        scope = st.radio("범위", ["ROI", "전체 영상"] if roi else ["전체 영상"], horizontal=True, key="fu_hscope")
        fig = plot_histograms({"A": res.a, "B": res.b}, roi if scope == "ROI" else None, cumulative=st.checkbox("누적 분포", key="fu_cum"))
        st.pyplot(fig)
        import matplotlib.pyplot as plt
        plt.close(fig)
    with t_prev:
        recs = [h["record"] for h in ss[HIST]] + [h["record"] for h in ss.get("ip_history", [])] + list(previous_records or [])
        recs = [r for r in recs if isinstance(r, dict)]
        if not recs:
            st.caption("불러올 이전 기록이 없습니다. 기록을 저장하면 여기에 나타납니다.")
        else:
            idx = st.selectbox("이전 기록", range(len(recs)), key="fu_prev_idx", format_func=lambda i: (
                f"{recs[i].get('created_at', '시각 없음')} · {recs[i].get('algorithm_label') or recs[i].get('algorithm') or '처리 없음'}"
                f" · {'경과 비교' if recs[i].get('kind') == 'followup_compare' else '영상 처리'}"
                f" · ROI {'있음' if recs[i].get('roi') else '없음'}"))
            st.json({k: recs[idx].get(k) for k in ("algorithm", "params", "roi")}, expanded=False)
            st.button("이 설정(알고리즘·설정값·ROI) 불러오기", on_click=_apply_previous, args=(recs[idx],), key="fu_prev_btn")
    with t_rep:
        notes = st.text_area("검토 메모", key="fu_notes", placeholder="관찰 내용, 후속 확인 사항 등")
        meta = dict(sha_a=ia.sha256, name_a=ia.filename, label_a=label_a, sha_b=ib.sha256, name_b=ib.filename, label_b=label_b)
        try:
            rec = make_followup_record(res, created_by=user, case_id=case_id, notes=notes, **meta)
        except ValueError as e:
            st.error(str(e))
            return
        rep = build_followup_report(res, rec)
        if st.button("비교 기록 저장", type="primary", key="fu_save"):
            d = rec.to_firestore_dict()
            fp = (rec.image_a["sha256"], rec.image_b["sha256"], rec.algorithm, str(sorted(rec.params.items())), str(rec.roi),
                  rec.align["mode"], rec.change_threshold, rec.notes)
            if any(h["fp"] == fp for h in ss[HIST]):
                st.warning("같은 영상·설정·ROI·메모의 비교 기록이 이미 저장되어 있어 중복 저장하지 않았습니다.")
            else:
                try:
                    if save_record is not None:
                        call_save_record(save_record, d, rep["comparison_png"])
                    ss[HIST].append({"fp": fp, "record": d})
                    st.success("비교 기록을 저장했습니다.")
                except Exception as e:  # 저장 실패 시 기록을 남기지 않아 DB/화면 불일치 방지
                    st.error(f"저장에 실패했습니다. 기록은 남기지 않았습니다. ({type(e).__name__}: {e})")
        c1, c2, c3 = st.columns(3)
        c1.download_button("HTML 리포트", rep["html"], "followup_report.html", "text/html", key="fu_dl_html")
        c2.download_button("Markdown 리포트", rep["markdown"], "followup_report.md", "text/markdown", key="fu_dl_md")
        c3.download_button("JSON 기록", rep["json"], "followup_record.json", "application/json", key="fu_dl_json")
        with st.expander("리포트 미리보기"):
            st.markdown(rep["markdown"])
        st.markdown("**이 세션의 비교 기록**")
        if ss[HIST]:
            st.dataframe(pd.DataFrame([{"시각(UTC)": h["record"]["created_at"], "A": h["record"]["image_a"]["label"], "B": h["record"]["image_b"]["label"],
                                        "처리": h["record"]["algorithm"] or "없음", "실행자": h["record"]["created_by"]} for h in reversed(ss[HIST])]),
                         use_container_width=True, hide_index=True)
        else:
            st.caption("아직 저장된 기록이 없습니다.")
