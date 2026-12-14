"""처리 이력 레코드와 리포트(Markdown / HTML / JSON) 생성.

- ProcessingRecord 는 Firestore '처리 이력' 컬렉션 문서 1건에 해당한다
  (영상 ID, 알고리즘·버전, 파라미터, ROI, 특징값, 실행자·시간 - 과제 안내문 7쪽).
  영상 바이트는 담지 않는다(영상은 Storage, 기록은 Firestore 로 역할 분리).
- 이 모듈은 Firebase 에 직접 접근하지 않는다. 저장은 팀 공통 DB 코드가 to_firestore_dict() 결과를 쓴다.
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
from .algorithms import ProcessResult, get_algorithm
from .compare import INTERPRETATION_NOTE, compare_images, side_by_side
from .histogram import figure_to_png, plot_histograms
from .roi import ROI, roi_stats

DISCLAIMER = "교육용 모의 케이스 결과입니다. 실제 진단이나 임상 성능을 입증하지 않습니다."


@dataclass
class ProcessingRecord:
    record_id: str
    image_sha256: str
    image_filename: str
    algorithm: str
    algorithm_label: str
    algorithm_version: str
    params: dict
    roi: dict | None
    stats_before: dict
    stats_after: dict
    metrics: dict
    extras: dict
    result_sha256: str
    created_by: str
    created_at: str
    case_id: str | None = None
    notes: str = ""

    def to_firestore_dict(self) -> dict:
        """Firestore 에 그대로 쓸 수 있는 JSON 호환 dict (inf/NaN/numpy 타입 없음)."""
        return json.loads(json.dumps(self.__dict__, default=_json_default, allow_nan=False))


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(f"JSON 직렬화 불가: {type(o)}")


def make_record(original: np.ndarray, result: ProcessResult, *, image_sha256: str, image_filename: str,
                created_by: str, roi: ROI | None = None, case_id: str | None = None, notes: str = "") -> ProcessingRecord:
    """처리 1회를 이력 레코드로 만든다. created_by 는 로그인한 사용자(UID/이메일)를 넣는다."""
    if not created_by or not str(created_by).strip():
        raise ValueError("created_by(실행자)가 비어 있습니다. 로그인한 사용자 정보가 필요합니다.")
    algo = get_algorithm(result.algorithm)
    return ProcessingRecord(
        record_id=uuid.uuid4().hex, image_sha256=image_sha256, image_filename=image_filename,
        algorithm=algo.key, algorithm_label=algo.label, algorithm_version=f"imageproc-{__version__}",
        params=dict(result.params), roi=roi.to_dict() if roi else None,
        stats_before=roi_stats(original, roi), stats_after=roi_stats(result.image, roi),
        metrics=compare_images(original, result.image, roi), extras=dict(result.extras),
        result_sha256=hashlib.sha256(result.image.tobytes()).hexdigest(),
        created_by=str(created_by).strip(), created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        case_id=case_id, notes=notes.strip(),
    )


def _fmt(v, nd=2):
    return "—" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def _png_b64(img: np.ndarray) -> str:
    ok, buf = cv2.imencode(".png", img)
    if not ok:  # pragma: no cover
        raise RuntimeError("PNG 인코딩 실패")
    return base64.b64encode(buf.tobytes()).decode()


@dataclass
class Report:
    record: ProcessingRecord
    markdown: str
    html: str
    json: str
    figures: dict = field(default_factory=dict)   # {"comparison": png bytes, "histogram": png bytes}


def build_report(original: np.ndarray, result: ProcessResult, record: ProcessingRecord, roi: ROI | None = None) -> Report:
    """기록 + 전후 비교 이미지 + 히스토그램을 묶은 리포트(MD/HTML/JSON)를 만든다."""
    comp = side_by_side(original, result.image, roi, ("Original", record.algorithm))
    comp_png = cv2.imencode(".png", comp)[1].tobytes()
    hist_png = figure_to_png(plot_histograms({"Original": original, record.algorithm: result.image}, roi))
    r, m = record, record.metrics
    param_txt = ", ".join(f"{k}={v}" for k, v in r.params.items()) or "(설정값 없음)"
    roi_txt = f"x={r.roi['x']}, y={r.roi['y']}, w={r.roi['w']}, h={r.roi['h']}" if r.roi else "전체 영상"

    rows = [("평균", r.stats_before["mean"], r.stats_after["mean"]), ("표준편차", r.stats_before["std"], r.stats_after["std"]),
            ("분산", r.stats_before["variance"], r.stats_after["variance"]), ("최소", r.stats_before["min"], r.stats_after["min"]),
            ("최대", r.stats_before["max"], r.stats_after["max"]), ("중앙값", r.stats_before["median"], r.stats_after["median"])]
    md = [f"# 영상처리 리포트", "", f"> {DISCLAIMER}", "",
          "| 항목 | 값 |", "|---|---|",
          f"| 케이스 ID | {r.case_id or '—'} |", f"| 영상 | {r.image_filename} |", f"| 원본 SHA-256 | `{r.image_sha256[:16]}…` |",
          f"| 알고리즘 | {r.algorithm_label} (`{r.algorithm}`, {r.algorithm_version}) |", f"| 설정값 | {param_txt} |",
          f"| ROI | {roi_txt} (면적 {r.stats_before['area_px']} px) |", f"| 실행자 | {r.created_by} |", f"| 실행 시각(UTC) | {r.created_at} |",
          "", "## ROI 통계 (처리 전/후)", "", "| 지표 | 처리 전 | 처리 후 |", "|---|---|---|"]
    md += [f"| {n} | {_fmt(a)} | {_fmt(b)} |" for n, a, b in rows]
    md += ["", "## 비교 지표", "", "| 지표 | 값 |", "|---|---|",
           f"| PSNR (dB) | {_fmt(m['psnr_db'])} |", f"| SSIM | {_fmt(m['ssim'], 3)} |", f"| MSE | {_fmt(m['mse'])} |",
           f"| 엔트로피 (전→후) | {_fmt(m['entropy_orig'])} → {_fmt(m['entropy_proc'])} |",
           f"| 선명도(Laplacian 분산) (전→후) | {_fmt(m['sharpness_orig'])} → {_fmt(m['sharpness_proc'])} |",
           "", f"_해석 주의: {INTERPRETATION_NOTE}_"]
    if r.extras:
        md += ["", "추가 결과: " + ", ".join(f"{k}={_fmt(v)}" for k, v in r.extras.items())]
    if r.notes:
        md += ["", "## 검토 메모", "", r.notes]
    markdown = "\n".join(md) + "\n"

    e = html.escape
    body = "".join(f"<tr><th>{e(n)}</th><td>{e(_fmt(a))}</td><td>{e(_fmt(b))}</td></tr>" for n, a, b in rows)
    html_doc = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>영상처리 리포트</title>
<style>body{{font-family:system-ui,'Noto Sans KR',sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#222}}
table{{border-collapse:collapse;margin:.6rem 0}}td,th{{border:1px solid #ccc;padding:.3rem .7rem;text-align:left}}
.note{{background:#f4f4f4;border-left:4px solid #888;padding:.6rem 1rem}}img{{max-width:100%}}</style></head><body>
<h1>영상처리 리포트</h1><p class="note">{e(DISCLAIMER)}</p>
<table><tr><th>케이스 ID</th><td>{e(r.case_id or '—')}</td></tr><tr><th>영상</th><td>{e(r.image_filename)}</td></tr>
<tr><th>알고리즘</th><td>{e(r.algorithm_label)} ({e(r.algorithm_version)})</td></tr><tr><th>설정값</th><td>{e(param_txt)}</td></tr>
<tr><th>ROI</th><td>{e(roi_txt)}</td></tr><tr><th>실행자</th><td>{e(r.created_by)}</td></tr><tr><th>실행 시각(UTC)</th><td>{e(r.created_at)}</td></tr></table>
<h2>전후 비교</h2><img alt="comparison" src="data:image/png;base64,{base64.b64encode(comp_png).decode()}">
<h2>히스토그램</h2><img alt="histogram" src="data:image/png;base64,{base64.b64encode(hist_png).decode()}">
<h2>ROI 통계</h2><table><tr><th>지표</th><th>처리 전</th><th>처리 후</th></tr>{body}</table>
<h2>비교 지표</h2><table><tr><th>PSNR (dB)</th><td>{e(_fmt(m['psnr_db']))}</td></tr><tr><th>SSIM</th><td>{e(_fmt(m['ssim'], 3))}</td></tr>
<tr><th>엔트로피</th><td>{e(_fmt(m['entropy_orig']))} → {e(_fmt(m['entropy_proc']))}</td></tr>
<tr><th>선명도</th><td>{e(_fmt(m['sharpness_orig']))} → {e(_fmt(m['sharpness_proc']))}</td></tr></table>
<p class="note">해석 주의: {e(INTERPRETATION_NOTE)}</p>
{'<h2>검토 메모</h2><p>' + e(r.notes).replace(chr(10), '<br>') + '</p>' if r.notes else ''}</body></html>"""
    return Report(record=record, markdown=markdown, html=html_doc,
                  json=json.dumps(record.to_firestore_dict(), ensure_ascii=False, indent=2),
                  figures={"comparison": comp_png, "histogram": hist_png})
