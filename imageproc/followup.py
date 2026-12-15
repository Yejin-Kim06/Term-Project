"""경과 영상 비교 - 같은 모의 케이스의 두 시점(A=이전, B=이후) 영상을 같은 ROI·설정으로 비교한다.

과제 안내문 6쪽 '경과 영상 비교' 특화 기능: 이전 ROI·처리 설정 불러오기와 비교 기록.
- 두 영상에 항상 같은 알고리즘·설정값·ROI 를 적용해 조건을 맞춘다.
- 크기가 다르거나 위치가 어긋난 영상은 정렬 옵션(none / resize / translate)으로 처리하고, 어떻게 맞췄는지 기록한다.
- 변화량(ROI 통계 차이, 밝은 영역 면적 변화, 변화 화소 비율)은 교육용 지표다. 촬영 조건 차이로 밝기가 달라질 수 있어
  '병변이 커졌다/작아졌다'를 단정하지 않는다(리포트·화면에 주의 문구).
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

import cv2
import numpy as np

from . import __version__
from .algorithms import ParameterError, apply_algorithm, get_algorithm, validate_params
from .compare import compare_images, difference_image
from .histogram import figure_to_png, plot_histograms
from .io import to_gray
from .report import DISCLAIMER, _fmt, _json_default
from .roi import ROI, ROIError, roi_stats

FOLLOWUP_NOTE = ("두 시점의 밝기 차이는 촬영·장비 조건 차이에서도 생길 수 있고, 밝은 영역 면적은 ROI 와 Otsu 임계값에 따라 달라집니다. "
                 "이 수치는 교육용 비교 지표이며 병변의 실제 크기 변화나 임상 판단을 뜻하지 않습니다.")
ALIGN_MODES = ("none", "resize", "translate")


class FollowupError(ValueError):
    """비교할 수 없는 입력(크기 불일치, 정렬 실패, 이전 설정 불러오기 실패 등). 메시지는 사용자에게 그대로 보여준다."""


# --------------------------------------------------------------------------- 정렬
def align_images(a: np.ndarray, b: np.ndarray, mode: str = "none") -> tuple[np.ndarray, dict]:
    """B 를 A 에 맞춘다. 반환: (정렬된 B, info). info = {mode, resized, shift_xy, warnings}."""
    if mode not in ALIGN_MODES:
        raise FollowupError(f"알 수 없는 정렬 방식: {mode} (가능: {ALIGN_MODES})")
    a, b = to_gray(a), to_gray(b)
    info = {"mode": mode, "resized": False, "shift_xy": None, "warnings": []}
    if a.shape != b.shape:
        if mode == "none":
            raise FollowupError(f"두 영상의 크기가 다릅니다 (A {a.shape[1]}×{a.shape[0]}, B {b.shape[1]}×{b.shape[0]}). "
                                f"정렬 방식을 '크기 맞춤' 또는 '이동 보정'으로 선택하세요.")
        if abs(a.shape[1] / a.shape[0] - b.shape[1] / b.shape[0]) > 0.02:
            raise FollowupError("두 영상의 가로세로 비율이 달라 크기를 맞출 수 없습니다. 같은 촬영 방향의 영상을 선택하세요.")
        b = cv2.resize(b, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_LINEAR)
        info["resized"] = True
        info["warnings"].append("B 영상을 A 크기로 보간해 맞췄습니다(화소 크기가 달라 면적 값은 참고용).")
    if mode == "translate":
        win = cv2.createHanningWindow((a.shape[1], a.shape[0]), cv2.CV_32F)
        (dx, dy), response = cv2.phaseCorrelate(a.astype(np.float32), b.astype(np.float32), win)
        limit = 0.25 * min(a.shape)
        if abs(dx) > limit or abs(dy) > limit:
            raise FollowupError(f"두 영상의 위치 차이가 너무 큽니다 (이동량 x={dx:.1f}, y={dy:.1f} px). 같은 부위의 영상인지 확인하세요.")
        if response < 0.05:
            info["warnings"].append("이동 보정의 신뢰도가 낮습니다. 결과를 눈으로 확인하세요.")
        M = np.float32([[1, 0, -dx], [0, 1, -dy]])
        b = cv2.warpAffine(b, M, (a.shape[1], a.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        info["shift_xy"] = [round(float(dx), 2), round(float(dy), 2)]
        info["response"] = round(float(response), 3)
    return np.ascontiguousarray(b), info


# --------------------------------------------------------------------------- 면적 측정
def roi_bright_area(img: np.ndarray, roi: ROI | None) -> dict:
    """ROI(없으면 전체) 안에서 Otsu 로 나눈 밝은 영역의 면적(px). 대비가 거의 없으면 reliable=False."""
    g = to_gray(img)
    region = g if roi is None else roi.crop(g)
    if int(region.max()) - int(region.min()) < 20:
        return {"area_px": 0, "threshold": None, "reliable": False}
    t, mask = cv2.threshold(cv2.GaussianBlur(region, (5, 5), 0), 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    return {"area_px": int(np.count_nonzero(mask)), "threshold": float(t), "reliable": True}


# --------------------------------------------------------------------------- 비교
@dataclass
class FollowupResult:
    a: np.ndarray                 # 처리된 A
    b: np.ndarray                 # 정렬·처리된 B
    diff: np.ndarray              # |A-B| 정규화 영상
    algorithm: str | None
    params: dict
    roi: ROI | None
    align: dict
    stats_a: dict
    stats_b: dict
    delta: dict
    metrics: dict
    area_a: dict
    area_b: dict
    change_threshold: int
    change_fraction: float
    pixel_spacing_mm: float | None
    warnings: list = field(default_factory=list)


def compare_timepoints(a: np.ndarray, b: np.ndarray, *, algorithm: str | None = None, params: dict | None = None,
                       roi: ROI | None = None, align: str = "none", change_threshold: int = 25,
                       pixel_spacing_mm: float | None = None) -> FollowupResult:
    """두 시점 영상(uint8)을 같은 설정·ROI 로 비교한다. algorithm=None 이면 처리 없이 비교."""
    for name, im in (("A", a), ("B", b)):
        if not isinstance(im, np.ndarray) or im.dtype != np.uint8 or im.ndim not in (2, 3) or im.size == 0:
            raise FollowupError(f"영상 {name} 가 올바르지 않습니다.")
    if not 1 <= int(change_threshold) <= 255:
        raise FollowupError("변화 판단 기준(change_threshold)은 1~255 이어야 합니다.")
    if pixel_spacing_mm is not None and not (np.isfinite(pixel_spacing_mm) and pixel_spacing_mm > 0):
        raise FollowupError("화소 간격(mm)은 0보다 큰 숫자여야 합니다.")
    ga = to_gray(a)
    gb, info = align_images(ga, b, align)
    try:
        if roi is not None:
            roi.validate(ga.shape)
        if algorithm is None:
            pa, pb, p = ga, gb, {}
        else:
            ra, rb = apply_algorithm(algorithm, ga, params), apply_algorithm(algorithm, gb, params)
            pa, pb, p = ra.image, rb.image, ra.params
    except (ROIError, ParameterError) as e:
        raise FollowupError(str(e)) from e

    sa, sb = roi_stats(pa, roi), roi_stats(pb, roi)
    aa, ab = roi_bright_area(pa, roi), roi_bright_area(pb, roi)
    rd = lambda x: None if x is None else float(x)
    delta = {
        "mean_diff": sb["mean"] - sa["mean"],
        "mean_pct": (sb["mean"] - sa["mean"]) / sa["mean"] * 100 if sa["mean"] > 0 else None,
        "std_diff": sb["std"] - sa["std"],
        "area_diff_px": ab["area_px"] - aa["area_px"],
        "area_ratio": ab["area_px"] / aa["area_px"] if aa["area_px"] > 0 else None,
    }
    if pixel_spacing_mm:
        delta["area_a_mm2"] = aa["area_px"] * pixel_spacing_mm ** 2
        delta["area_b_mm2"] = ab["area_px"] * pixel_spacing_mm ** 2
    d = np.abs(pa.astype(np.int16) - pb.astype(np.int16))
    dr = d if roi is None else roi.crop(d)
    warnings = list(info["warnings"])
    if not (aa["reliable"] and ab["reliable"]):
        warnings.append("ROI 안의 밝기 대비가 낮아 면적 값이 신뢰하기 어렵습니다.")
    return FollowupResult(a=pa, b=pb, diff=difference_image(pa, pb), algorithm=algorithm, params=p, roi=roi, align=info,
                          stats_a=sa, stats_b=sb, delta={k: rd(v) for k, v in delta.items()}, metrics=compare_images(pa, pb, roi),
                          area_a=aa, area_b=ab, change_threshold=int(change_threshold),
                          change_fraction=float(np.mean(dr > change_threshold)), pixel_spacing_mm=pixel_spacing_mm, warnings=warnings)


# --------------------------------------------------------------------------- 기록 / 이전 설정 불러오기
@dataclass
class FollowupRecord:
    record_id: str
    case_id: str | None
    image_a: dict
    image_b: dict
    algorithm: str | None
    params: dict
    roi: dict | None
    align: dict
    stats_a: dict
    stats_b: dict
    delta: dict
    metrics: dict
    area_a: dict
    area_b: dict
    change_threshold: int
    change_fraction: float
    warnings: list
    created_by: str
    created_at: str
    algorithm_version: str
    notes: str = ""
    kind: str = "followup_compare"

    def to_firestore_dict(self) -> dict:
        return json.loads(json.dumps(self.__dict__, default=_json_default, allow_nan=False))


def make_followup_record(result: FollowupResult, *, sha_a: str, name_a: str, label_a: str, sha_b: str, name_b: str,
                         label_b: str, created_by: str, case_id: str | None = None, notes: str = "") -> FollowupRecord:
    if not created_by or not str(created_by).strip():
        raise ValueError("created_by(실행자)가 비어 있습니다. 로그인한 사용자 정보가 필요합니다.")
    return FollowupRecord(
        record_id=uuid.uuid4().hex, case_id=case_id,
        image_a={"sha256": sha_a, "filename": name_a, "label": label_a}, image_b={"sha256": sha_b, "filename": name_b, "label": label_b},
        algorithm=result.algorithm, params=dict(result.params), roi=result.roi.to_dict() if result.roi else None, align=result.align,
        stats_a=result.stats_a, stats_b=result.stats_b, delta=result.delta, metrics=result.metrics,
        area_a=result.area_a, area_b=result.area_b, change_threshold=result.change_threshold,
        change_fraction=result.change_fraction, warnings=list(result.warnings), created_by=str(created_by).strip(),
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), algorithm_version=f"imageproc-{__version__}",
        notes=notes.strip())


def restore_settings(record: dict) -> dict:
    """이전 기록(경과 비교 또는 처리 이력 dict)에서 알고리즘·설정값·ROI 를 다시 검증해 불러온다.

    반환: {"algorithm": key|None, "params": dict, "roi": ROI|None}. 손상/구버전 기록은 FollowupError.
    """
    if not isinstance(record, dict) or "algorithm" not in record:
        raise FollowupError("불러올 수 있는 처리 기록이 아닙니다(algorithm 항목 없음).")
    key = record.get("algorithm")
    try:
        params = {} if key is None else validate_params(key, record.get("params"))
        r = record.get("roi")
        roi = None if r is None else ROI(int(r["x"]), int(r["y"]), int(r["w"]), int(r["h"]))
    except (ParameterError, KeyError, TypeError, ValueError) as e:
        raise FollowupError(f"이전 설정을 불러올 수 없습니다: {e}") from e
    return {"algorithm": key, "params": params, "roi": roi}


# --------------------------------------------------------------------------- 리포트
def _comparison_image(res: FollowupResult, label_a: str, label_b: str) -> np.ndarray:
    def tile(img, text):
        bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        if res.roi is not None:
            cv2.rectangle(bgr, (res.roi.x, res.roi.y), (res.roi.x + res.roi.w - 1, res.roi.y + res.roi.h - 1), (0, 220, 255), 2)
        cv2.putText(bgr, text, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2, cv2.LINE_AA)
        return bgr
    # 라벨은 한글이 깨질 수 있어 이미지에는 A/B 만 표기한다.
    return np.hstack([tile(res.a, "A"), tile(res.b, "B"), tile(res.diff, "|A-B|")])


def build_followup_report(res: FollowupResult, rec: FollowupRecord) -> dict:
    """{"markdown","html","json","comparison_png","histogram_png"} 를 반환."""
    comp = cv2.imencode(".png", _comparison_image(res, rec.image_a["label"], rec.image_b["label"]))[1].tobytes()
    hist = figure_to_png(plot_histograms({"A": res.a, "B": res.b}, res.roi))
    d, sa, sb = rec.delta, rec.stats_a, rec.stats_b
    pct = "—" if d["mean_pct"] is None else f"{d['mean_pct']:+.1f}%"
    ratio = "—" if d["area_ratio"] is None else f"{d['area_ratio']:.2f}배"
    proc = f"{get_algorithm(rec.algorithm).label} ({', '.join(f'{k}={v}' for k, v in rec.params.items()) or '설정값 없음'})" if rec.algorithm else "처리 없음"
    roi_txt = f"x={rec.roi['x']}, y={rec.roi['y']}, w={rec.roi['w']}, h={rec.roi['h']}" if rec.roi else "전체 영상"
    align_txt = {"none": "없음", "resize": "크기 맞춤", "translate": "이동 보정"}[rec.align["mode"]] + (
        f" (이동 x={rec.align['shift_xy'][0]}, y={rec.align['shift_xy'][1]})" if rec.align.get("shift_xy") else "")
    rows = [("평균", sa["mean"], sb["mean"]), ("표준편차", sa["std"], sb["std"]), ("최소", sa["min"], sb["min"]), ("최대", sa["max"], sb["max"]),
            ("밝은 영역 면적(px)", rec.area_a["area_px"], rec.area_b["area_px"])]
    head = [("케이스 ID", rec.case_id or "—"), ("시점 A (이전)", f"{rec.image_a['label']} · {rec.image_a['filename']}"),
            ("시점 B (이후)", f"{rec.image_b['label']} · {rec.image_b['filename']}"), ("공통 처리", proc), ("ROI", roi_txt),
            ("정렬", align_txt), ("실행자", rec.created_by), ("실행 시각(UTC)", rec.created_at)]
    summ = [("평균 밝기 변화(B−A)", f"{d['mean_diff']:+.2f} ({pct})"), ("밝은 영역 면적 변화", f"{int(d['area_diff_px']):+d} px ({ratio})"),
            (f"변화 화소 비율 (|A−B|>{rec.change_threshold})", f"{rec.change_fraction * 100:.1f}%"),
            ("SSIM(A,B)", _fmt(rec.metrics["ssim"], 3)), ("PSNR(A,B) dB", _fmt(rec.metrics["psnr_db"]))]
    md = ["# 경과 영상 비교 리포트", "", f"> {DISCLAIMER}", "", "| 항목 | 값 |", "|---|---|"] + [f"| {k} | {v} |" for k, v in head]
    md += ["", "## 변화 요약", "", "| 지표 | 값 |", "|---|---|"] + [f"| {k} | {v} |" for k, v in summ]
    md += ["", "## ROI 통계 (A / B)", "", "| 지표 | A | B |", "|---|---|---|"] + [f"| {n} | {_fmt(x)} | {_fmt(y)} |" for n, x, y in rows]
    for w in rec.warnings:
        md.append(f"\n⚠ {w}")
    md += ["", f"_해석 주의: {FOLLOWUP_NOTE}_"]
    if rec.notes:
        md += ["", "## 검토 메모", "", rec.notes]
    e = html.escape
    th = "".join(f"<tr><th>{e(k)}</th><td>{e(str(v))}</td></tr>" for k, v in head)
    ts = "".join(f"<tr><th>{e(k)}</th><td>{e(str(v))}</td></tr>" for k, v in summ)
    tr = "".join(f"<tr><th>{e(n)}</th><td>{e(_fmt(x))}</td><td>{e(_fmt(y))}</td></tr>" for n, x, y in rows)
    warn = "".join(f"<p class='note'>⚠ {e(w)}</p>" for w in rec.warnings)
    html_doc = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>경과 영상 비교 리포트</title>
<style>body{{font-family:system-ui,'Noto Sans KR',sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;color:#222}}
table{{border-collapse:collapse;margin:.6rem 0}}td,th{{border:1px solid #ccc;padding:.3rem .7rem;text-align:left}}
.note{{background:#f4f4f4;border-left:4px solid #888;padding:.6rem 1rem}}img{{max-width:100%}}</style></head><body>
<h1>경과 영상 비교 리포트</h1><p class="note">{e(DISCLAIMER)}</p><table>{th}</table>{warn}
<h2>A / B / 차이</h2><img alt="comparison" src="data:image/png;base64,{base64.b64encode(comp).decode()}">
<h2>변화 요약</h2><table>{ts}</table><h2>ROI 통계</h2><table><tr><th>지표</th><th>A</th><th>B</th></tr>{tr}</table>
<h2>히스토그램</h2><img alt="histogram" src="data:image/png;base64,{base64.b64encode(hist).decode()}">
<p class="note">해석 주의: {e(FOLLOWUP_NOTE)}</p>{'<h2>검토 메모</h2><p>' + e(rec.notes).replace(chr(10), '<br>') + '</p>' if rec.notes else ''}</body></html>"""
    return {"markdown": "\n".join(md) + "\n", "html": html_doc, "json": json.dumps(rec.to_firestore_dict(), ensure_ascii=False, indent=2),
            "comparison_png": comp, "histogram_png": hist}
