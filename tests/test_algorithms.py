import numpy as np
import pytest

from imageproc.algorithms import (ALGORITHMS, ParameterError, apply_algorithm, default_params,
                                  list_algorithms, validate_params)
from imageproc.synthetic import make_condition, make_phantom


@pytest.fixture(scope="module")
def phantom():
    return make_phantom()


def test_at_least_three_distinct_categories():
    assert len({a.category for a in list_algorithms()}) >= 3
    assert len(ALGORITHMS) >= 10


@pytest.mark.parametrize("key", list(ALGORITHMS))
def test_every_algorithm_runs_without_mutating_input(phantom, key):
    before = phantom.copy()
    res = apply_algorithm(key, phantom, default_params(key))
    assert res.image.shape == phantom.shape and res.image.dtype == np.uint8
    assert np.array_equal(phantom, before)


def test_works_on_readonly_and_color_input(phantom):
    ro = phantom.copy()
    ro.setflags(write=False)
    assert apply_algorithm("clahe", ro).image.shape == ro.shape
    bgr = np.dstack([phantom] * 3)
    assert apply_algorithm("otsu", bgr).image.ndim == 2


def test_gamma_direction(phantom):
    assert apply_algorithm("gamma", phantom, {"gamma": 2.0}).image.mean() > phantom.mean()
    assert apply_algorithm("gamma", phantom, {"gamma": 0.5}).image.mean() < phantom.mean()


def test_hist_eq_and_clahe_raise_contrast(phantom):
    low = make_condition(phantom, "low_contrast")
    for key in ("hist_eq", "clahe"):
        assert apply_algorithm(key, low).image.std() > low.std()


def test_denoise_reduces_error_vs_clean(phantom):
    noisy = make_condition(phantom, "gaussian_noise")
    mse = lambda a: float(np.mean((a.astype(float) - phantom) ** 2))
    for key in ("gaussian", "median", "bilateral"):
        assert mse(apply_algorithm(key, noisy).image) < mse(noisy)


def test_median_beats_gaussian_on_salt_pepper(phantom):
    sp = make_condition(phantom, "salt_pepper")
    mse = lambda a: float(np.mean((a.astype(float) - phantom) ** 2))
    assert mse(apply_algorithm("median", sp).image) < mse(apply_algorithm("gaussian", sp).image)


def test_threshold_binary_and_invert(phantom):
    a = apply_algorithm("threshold", phantom, {"threshold": 100}).image
    b = apply_algorithm("threshold", phantom, {"threshold": 100, "invert": True}).image
    assert set(np.unique(a)) <= {0, 255} and np.array_equal(a, 255 - b)


def test_otsu_reports_threshold_between_modes(phantom):
    res = apply_algorithm("otsu", phantom, {"blur_ksize": 1})
    assert 25 < res.extras["threshold"] < 175


def test_canny_finds_edges_and_flat_image_has_none():
    flat = np.full((64, 64), 100, np.uint8)
    assert apply_algorithm("canny", flat).image.max() == 0
    assert apply_algorithm("canny", make_phantom()).image.max() == 255
    assert apply_algorithm("sobel", flat).image.max() == 0


@pytest.mark.parametrize("key,params,msg", [
    ("gaussian", {"ksize": 4}, "홀수"),
    ("gaussian", {"ksize": 99}, "범위"),
    ("gaussian", {"ksize": 5.5}, "정수"),
    ("gaussian", {"ksize": "a"}, "숫자"),
    ("gaussian", {"foo": 1}, "알 수 없는 설정값"),
    ("clahe", {"clip_limit": float("nan")}, "숫자"),
    ("canny", {"low": 200, "high": 100}, "하한"),
    ("nope", {}, "알 수 없는 알고리즘"),
])
def test_invalid_params_rejected_with_reason(key, params, msg):
    with pytest.raises(ParameterError, match=msg):
        validate_params(key, params)


def test_invalid_image_rejected():
    with pytest.raises(ParameterError):
        apply_algorithm("clahe", np.zeros((8, 8), np.float32))
    with pytest.raises(ParameterError):
        apply_algorithm("clahe", np.zeros((0, 0), np.uint8))
