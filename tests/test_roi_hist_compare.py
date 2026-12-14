import numpy as np
import pytest

from imageproc.algorithms import apply_algorithm
from imageproc.compare import compare_algorithms, compare_images, difference_image, parameter_sweep, side_by_side
from imageproc.histogram import compute_histogram, plot_histograms
from imageproc.roi import ROI, ROIError, draw_roi, roi_stats
from imageproc.synthetic import LESION_ROI, make_condition, make_phantom


def test_roi_stats_match_numpy():
    img = np.arange(100, dtype=np.uint8).reshape(10, 10)
    s = roi_stats(img, ROI(2, 3, 4, 5))
    ref = img[3:8, 2:6].astype(float)
    assert s["mean"] == pytest.approx(ref.mean()) and s["std"] == pytest.approx(ref.std())
    assert s["variance"] == pytest.approx(ref.var()) and s["area_px"] == 20
    assert s["min"] == ref.min() and s["max"] == ref.max()
    assert roi_stats(img)["area_px"] == 100


@pytest.mark.parametrize("roi", [ROI(-1, 0, 5, 5), ROI(0, 0, 0, 5), ROI(8, 8, 5, 5), ROI(0, 0, 11, 1), ROI(1.5, 0, 2, 2)])
def test_bad_roi_rejected(roi):
    with pytest.raises(ROIError):
        roi_stats(np.zeros((10, 10), np.uint8), roi)


def test_from_corners_order_free():
    assert ROI.from_corners(9, 8, 3, 2) == ROI(3, 2, 6, 6)


def test_draw_roi_does_not_modify_input():
    img = np.zeros((20, 20), np.uint8)
    out = draw_roi(img, ROI(2, 2, 5, 5))
    assert img.max() == 0 and out.ndim == 3 and out.max() > 0


def test_histogram_counts_sum_and_roi():
    img = make_phantom()
    c, e = compute_histogram(img)
    assert c.sum() == img.size and len(e) == 257
    r = ROI(*LESION_ROI)
    assert compute_histogram(img, r)[0].sum() == r.area
    with pytest.raises(ValueError):
        compute_histogram(img, bins=1)


def test_plot_histograms_returns_figure():
    img = make_phantom()
    fig = plot_histograms({"a": img, "b": 255 - img}, ROI(*LESION_ROI), cumulative=True)
    assert len(fig.axes[0].lines) == 2


def test_compare_identical_and_different():
    img = make_phantom()
    same = compare_images(img, img)
    assert same["mse"] == 0 and same["psnr_db"] is None and same["ssim"] == pytest.approx(1.0)
    diff = compare_images(img, make_condition(img, "gaussian_noise"))
    assert diff["psnr_db"] < 40 and diff["ssim"] < 1
    with pytest.raises(ValueError):
        compare_images(img, img[:-1])


def test_compare_respects_roi_and_small_roi():
    img = make_phantom()
    noisy = make_condition(img, "gaussian_noise")
    r = ROI(*LESION_ROI)
    assert compare_images(img, noisy, r)["mse"] != compare_images(img, noisy)["mse"]
    assert compare_images(img, noisy, ROI(0, 0, 2, 2))["ssim"] is None


def test_compare_algorithms_records_failed_config_without_stopping():
    img = make_phantom()
    rows = compare_algorithms(img, [("clahe", {}), ("gaussian", {"ksize": 4}), ("median", {"ksize": 5})])
    assert [bool(r["error"]) for r in rows] == [False, True, False]
    assert "홀수" in rows[1]["error"]


def test_parameter_sweep_changes_results():
    img = make_condition(make_phantom(), "gaussian_noise")
    rows = parameter_sweep(img, "gaussian", "ksize", [3, 9, 21])
    assert len({round(r["std_proc"], 3) for r in rows}) == 3 and [r["swept_value"] for r in rows] == [3, 9, 21]


def test_diff_and_side_by_side_shapes():
    img = make_phantom()
    proc = apply_algorithm("clahe", img).image
    assert difference_image(img, proc).shape == img.shape
    assert side_by_side(img, proc, ROI(*LESION_ROI)).shape == (256, 512, 3)
