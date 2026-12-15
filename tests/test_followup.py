import json

import cv2
import numpy as np
import pytest

from imageproc.followup import (FollowupError, align_images, build_followup_report, compare_timepoints,
                                make_followup_record, restore_settings, roi_bright_area)
from imageproc.report import make_record
from imageproc.algorithms import apply_algorithm
from imageproc.roi import ROI
from imageproc.synthetic import FOLLOWUP_ROI, make_followup_pair, make_phantom


@pytest.fixture(scope="module")
def pair():
    return make_followup_pair()


ROI_ = ROI(*FOLLOWUP_ROI)


def test_area_growth_matches_geometry(pair):
    r = compare_timepoints(*pair, roi=ROI_)
    assert r.delta["area_ratio"] == pytest.approx((28 / 22) ** 2, rel=0.05)
    assert r.delta["area_diff_px"] > 0 and r.delta["mean_diff"] > 0


def test_identical_images_show_no_change():
    img = make_phantom()
    r = compare_timepoints(img, img.copy(), roi=ROI_)
    assert r.delta["mean_diff"] == 0 and r.delta["area_diff_px"] == 0 and r.change_fraction == 0
    assert r.metrics["psnr_db"] is None


def test_same_settings_applied_to_both(pair):
    r = compare_timepoints(*pair, algorithm="gaussian", params={"ksize": 5}, roi=ROI_)
    assert r.params == {"ksize": 5, "sigma": 0.0} and r.algorithm == "gaussian"
    ref_a = apply_algorithm("gaussian", pair[0], {"ksize": 5}).image
    assert np.array_equal(r.a, ref_a)


def test_inputs_not_modified(pair):
    a, b = pair[0].copy(), pair[1].copy()
    compare_timepoints(a, b, algorithm="clahe", roi=ROI_, align="translate")
    assert np.array_equal(a, pair[0]) and np.array_equal(b, pair[1])


def test_size_mismatch_needs_alignment_option(pair):
    small = cv2.resize(pair[1], (128, 128))
    with pytest.raises(FollowupError, match="크기가 다릅니다"):
        compare_timepoints(pair[0], small)
    r = compare_timepoints(pair[0], small, align="resize", roi=ROI_)
    assert r.align["resized"] and r.warnings
    with pytest.raises(FollowupError, match="비율"):
        compare_timepoints(pair[0], cv2.resize(pair[1], (256, 128)), align="resize")


def test_translate_alignment_recovers_shift(pair):
    shifted = cv2.warpAffine(pair[1], np.float32([[1, 0, 7], [0, 1, -4]]), (256, 256), borderMode=cv2.BORDER_REPLICATE)
    aligned, info = align_images(pair[0], shifted, "translate")
    assert info["shift_xy"] == pytest.approx([7, -4], abs=0.5)
    err = lambda x: np.abs(x.astype(int) - pair[1].astype(int)).mean()
    assert err(aligned) < err(shifted) / 5
    far = cv2.warpAffine(pair[1], np.float32([[1, 0, 120], [0, 1, 0]]), (256, 256))
    with pytest.raises(FollowupError, match="위치 차이"):
        align_images(pair[0], far, "translate")


@pytest.mark.parametrize("kw,msg", [
    ({"roi": ROI(250, 250, 20, 20)}, "범위"), ({"algorithm": "gaussian", "params": {"ksize": 4}}, "홀수"),
    ({"algorithm": "nope"}, "알 수 없는"), ({"change_threshold": 0}, "1~255"), ({"align": "x"}, "정렬"),
    ({"pixel_spacing_mm": -1}, "화소 간격"),
])
def test_invalid_inputs_have_reason(pair, kw, msg):
    with pytest.raises(FollowupError, match=msg):
        compare_timepoints(*pair, **kw)


def test_invalid_image():
    with pytest.raises(FollowupError):
        compare_timepoints(np.zeros((8, 8), np.float32), np.zeros((8, 8), np.uint8))


def test_low_contrast_roi_flagged_unreliable():
    flat = np.full((64, 64), 100, np.uint8)
    assert roi_bright_area(flat, None)["reliable"] is False
    assert compare_timepoints(flat, flat).warnings


def test_pixel_spacing_gives_mm2(pair):
    r = compare_timepoints(*pair, roi=ROI_, pixel_spacing_mm=0.5)
    assert r.delta["area_b_mm2"] == pytest.approx(r.area_b["area_px"] * 0.25)


def _record(pair, **kw):
    r = compare_timepoints(*pair, roi=ROI_, **kw)
    return r, make_followup_record(r, sha_a="a" * 64, name_a="t0.png", label_a="2026-10-01 (기준)", sha_b="b" * 64,
                                   name_b="t1.png", label_b="2026-11-01", created_by="kim", case_id="CASE-001", notes="<b>메모</b>")


def test_record_json_and_requires_user(pair):
    r, rec = _record(pair)
    json.dumps(rec.to_firestore_dict(), allow_nan=False)
    with pytest.raises(ValueError, match="실행자"):
        make_followup_record(r, sha_a="a", name_a="a", label_a="A", sha_b="b", name_b="b", label_b="B", created_by=" ")


def test_restore_settings_roundtrip_and_from_processing_record(pair):
    r, rec = _record(pair, algorithm="clahe", params={"clip_limit": 3.0})
    s = restore_settings(rec.to_firestore_dict())
    assert s["algorithm"] == "clahe" and s["params"]["clip_limit"] == 3.0 and s["roi"] == ROI_
    res = apply_algorithm("median", pair[0], {"ksize": 7})
    pr = make_record(pair[0], res, image_sha256="x", image_filename="a.png", created_by="u", roi=ROI_)
    assert restore_settings(pr.to_firestore_dict())["params"]["ksize"] == 7
    assert restore_settings({"algorithm": None, "roi": None})["algorithm"] is None


@pytest.mark.parametrize("bad", [{}, "x", {"algorithm": "gaussian", "params": {"ksize": 4}},
                                 {"algorithm": "clahe", "params": {}, "roi": {"x": 1}}, {"algorithm": "zzz"}])
def test_restore_settings_rejects_broken_records(bad):
    with pytest.raises(FollowupError):
        restore_settings(bad)


def test_report_escapes_and_has_figures(pair):
    r, rec = _record(pair)
    rep = build_followup_report(r, rec)
    assert "<b>메모</b>" not in rep["html"] and "&lt;b&gt;" in rep["html"]
    assert "경과 영상 비교 리포트" in rep["markdown"] and "교육용" in rep["markdown"] and "배" in rep["markdown"]
    assert rep["html"].count("data:image/png;base64,") == 2 and json.loads(rep["json"])["kind"] == "followup_compare"
