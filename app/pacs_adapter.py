"""영상처리 기록 <-> 팀 DB(pacs_db.PacsDB) 변환.

이 모듈은 pacs_db 를 import 하지 않고 PacsDB 객체의 메서드(add_run, list_runs)만 호출한다(덕 타이핑).
Firestore 규칙: cases/{case}/runs/{runId} 문서 = image_id, algorithm, params, roi, features, result_path ...

저장 형태
- 영상처리: algorithm = 알고리즘 key(예 "clahe"), params, roi, features.kind = "processing"
- 경과 비교: algorithm = "followup_compare", image_id = 이후 영상(B), params 에 처리 설정·A 영상 id·정렬 방식,
             features.kind = "followup_compare"
- request_id 는 내용(영상·설정·ROI·결과 해시·메모)에서 계산해, 같은 내용을 다시 저장해도 기록이 1건만 남는다.
"""
from __future__ import annotations

import hashlib
import json
from typing import Callable

from imageproc.algorithms import ALGORITHMS

FOLLOWUP_ALGORITHM = "followup_compare"


def request_id_for(*parts) -> str:
    """PacsDB.add_run 의 request_id 규칙(영문·숫자·-·_ 8~64자)에 맞는 결정적 ID."""
    blob = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:40]


def processing_run_args(record: dict, image_id: str) -> dict:
    """영상처리 기록(ProcessingRecord dict) -> PacsDB.add_run 인자."""
    features = {
        "kind": "processing", "algorithm_label": record["algorithm_label"], "algorithm_version": record["algorithm_version"],
        "stats_before": record["stats_before"], "stats_after": record["stats_after"], "metrics": record["metrics"],
        "extras": record["extras"], "image_sha256": record["image_sha256"], "result_sha256": record["result_sha256"],
        "notes": record["notes"], "created_by": record["created_by"],
    }
    return {
        "image_id": image_id, "algorithm": record["algorithm"], "params": record["params"], "roi": record["roi"],
        "features": features,
        "request_id": request_id_for("processing", image_id, record["algorithm"], record["params"], record["roi"],
                                     record["result_sha256"], record["notes"]),
    }


def followup_run_args(record: dict, image_a_id: str, image_b_id: str) -> dict:
    """경과 비교 기록(FollowupRecord dict) -> PacsDB.add_run 인자(이후 영상 B 에 붙여 저장)."""
    params = {
        "processing_algorithm": record["algorithm"], "processing_params": record["params"],
        "align": record["align"]["mode"], "shift_xy": record["align"].get("shift_xy"),
        "change_threshold": record["change_threshold"], "image_a_id": image_a_id, "image_b_id": image_b_id,
        "label_a": record["image_a"]["label"], "label_b": record["image_b"]["label"],
    }
    features = {
        "kind": "followup_compare", "algorithm_version": record["algorithm_version"], "stats_a": record["stats_a"],
        "stats_b": record["stats_b"], "delta": record["delta"], "metrics": record["metrics"], "area_a": record["area_a"],
        "area_b": record["area_b"], "change_fraction": record["change_fraction"], "warnings": record["warnings"],
        "image_a_sha256": record["image_a"]["sha256"], "image_b_sha256": record["image_b"]["sha256"],
        "notes": record["notes"], "created_by": record["created_by"],
    }
    return {
        "image_id": image_b_id, "algorithm": FOLLOWUP_ALGORITHM, "params": params, "roi": record["roi"], "features": features,
        "request_id": request_id_for("followup", image_a_id, image_b_id, record["algorithm"], record["params"], record["roi"],
                                     params["align"], record["change_threshold"], record["notes"]),
    }


def make_processing_saver(db, uid: str, case_id: str, image_id: str) -> Callable:
    """render_processing_page(save_record=...) 에 넘길 함수. 권한·상태 오류는 PacsError 로 그대로 올라간다."""
    def save(record: dict, result_png: bytes | None = None):
        return db.add_run(uid, case_id, result_bytes=result_png, result_name="result.png", **processing_run_args(record, image_id))
    return save


def make_followup_saver(db, uid: str, case_id: str, image_a_id: str, image_b_id: str) -> Callable:
    def save(record: dict, result_png: bytes | None = None):
        return db.add_run(uid, case_id, result_bytes=result_png, result_name="comparison.png",
                          **followup_run_args(record, image_a_id, image_b_id))
    return save


def runs_to_records(runs: list[dict]) -> list[dict]:
    """db.list_runs 결과 -> '이전 설정 불러오기'가 읽는 기록 dict. 우리 알고리즘이 아닌 기록(다른 담당자 것)은 제외."""
    out = []
    for r in runs:
        kind = (r.get("features") or {}).get("kind")
        if r.get("algorithm") == FOLLOWUP_ALGORITHM:
            p = r.get("params") or {}
            out.append({"kind": "followup_compare", "algorithm": p.get("processing_algorithm"), "params": p.get("processing_params") or {},
                        "roi": r.get("roi"), "created_at": r.get("run_at")})
        elif kind == "processing" and r.get("algorithm") in ALGORITHMS:
            out.append({"kind": "processing", "algorithm": r["algorithm"], "params": r.get("params") or {}, "roi": r.get("roi"),
                        "algorithm_label": ALGORITHMS[r["algorithm"]].label, "created_at": r.get("run_at")})
    return out
