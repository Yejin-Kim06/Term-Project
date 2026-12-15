import cv2
import numpy as np
import pytest

from app.viewer_utils import apply_window, auto_window, load_dicom, zoom


def test_load_png_bytes():
    ok, encoded = cv2.imencode(".png", np.full((8, 6), 100, np.uint8))
    assert ok
    image, info = load_dicom(encoded.tobytes())
    assert image.shape == (8, 6)
    assert info["모달리티"] == "PNG/JPEG"


def test_invalid_image_has_clear_error():
    with pytest.raises(ValueError, match="지원하지 않는"):
        load_dicom(b"not an image")


def test_apply_window_and_auto_window():
    image = np.array([[-200, 40, 500]], dtype=np.float32)
    assert apply_window(image, 40, 400).tolist() == [[0, 127, 255]]
    center, width = auto_window(np.arange(100, dtype=np.float32).reshape(10, 10))
    assert 0 < center < 99
    assert 0 < width <= 99


def test_zoom_keeps_expected_size_at_edges():
    image = np.zeros((100, 200), dtype=np.uint8)
    assert zoom(image, 2, 0.5, 0.5).shape == (50, 100)
    assert zoom(image, 4, 1.0, 1.0).shape == (25, 50)
