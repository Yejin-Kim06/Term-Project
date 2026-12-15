import numpy as np

from viewer_utils import apply_window, auto_window, zoom


def test_apply_window():
    image = np.array([[-200, 40, 500]], dtype=np.float32)
    assert apply_window(image, 40, 400).tolist() == [[0, 127, 255]]


def test_zoom_size():
    image = np.zeros((100, 200), dtype=np.uint8)
    assert zoom(image, 2, 0.5, 0.5).shape == (50, 100)
    assert zoom(image, 4, 1.0, 1.0).shape == (25, 50)     # 끝으로 가도 크기 유지


def test_auto_window_inside_range():
    image = np.arange(100, dtype=np.float32).reshape(10, 10)
    center, width = auto_window(image)
    assert 0 < center < 99 and 0 < width <= 99


def test_load_png():
    import cv2
    from viewer_utils import load_dicom
    ok, png = cv2.imencode(".png", np.full((8, 6), 100, np.uint8))
    image, info = load_dicom(png.tobytes())
    assert image.shape == (8, 6) and info["모달리티"] == "PNG/JPEG"
