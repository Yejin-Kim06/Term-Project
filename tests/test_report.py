import json

import numpy as np
import pytest

from imageproc.algorithms import apply_algorithm
from imageproc.report import build_report, make_record
from imageproc.roi import ROI
from imageproc.synthetic import LESION_ROI, make_phantom


def _rec(key="clahe", params=None, notes="", user="kim@example.com", roi=ROI(*LESION_ROI)):
    img = make_phantom()
    res = apply_algorithm(key, img, params)
    return img, res, make_record(img, res, image_sha256="ab" * 32, image_filename="p.png",
                                 created_by=user, roi=roi, case_id="CASE-001", notes=notes)


def test_record_is_json_serializable_for_every_algorithm():
    from imageproc.algorithms import ALGORITHMS
    for key in ALGORITHMS:
        _, _, rec = _rec(key)
        d = rec.to_firestore_dict()
        json.dumps(d, allow_nan=False)
        assert d["algorithm"] == key and d["created_by"] and d["created_at"].endswith("+00:00")


def test_identical_images_do_not_produce_infinity():
    img = make_phantom()
    res = apply_algorithm("gamma", img, {"gamma": 1.0})   # 입력과 동일한 결과
    rec = make_record(img, res, image_sha256="x", image_filename="a.png", created_by="u")
    assert rec.to_firestore_dict()["metrics"]["psnr_db"] is None


def test_requires_user():
    with pytest.raises(ValueError, match="실행자"):
        _rec(user="  ")


def test_record_has_no_image_bytes_and_tracks_source():
    _, _, rec = _rec()
    d = rec.to_firestore_dict()
    assert d["image_sha256"] == "ab" * 32 and len(d["result_sha256"]) == 64
    assert all(not isinstance(v, (bytes, np.ndarray)) for v in d.values())


def test_report_contents_and_escaping():
    img, res, rec = _rec(notes="<script>alert(1)</script>\n두번째 줄")
    rep = build_report(img, res, rec, ROI(*LESION_ROI))
    assert "<script>alert" not in rep.html and "&lt;script&gt;" in rep.html
    assert "CASE-001" in rep.markdown and "clip_limit=2.0" in rep.markdown and "교육용" in rep.markdown
    assert rep.html.count("data:image/png;base64,") == 2
    assert json.loads(rep.json)["algorithm"] == "clahe"
    assert rep.figures["comparison"][:4] == b"\x89PNG"


def test_report_without_roi_and_without_notes():
    img, res, rec = _rec(roi=None)
    rep = build_report(img, res, rec, None)
    assert "전체 영상" in rep.markdown and "검토 메모" not in rep.markdown
