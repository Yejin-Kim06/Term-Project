"""이미지 Viewer 계산 함수. DICOM 및 PNG/JPEG 바이트를 화면 표시용 배열로 변환한다."""
from __future__ import annotations

from io import BytesIO

import cv2
import numpy as np


def load_dicom(data: bytes):
    """영상 바이트를 읽어 (float32 픽셀 배열, 메타정보)를 반환한다."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError("비어 있는 영상 파일입니다.")

    if data[128:132] != b"DICM":
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise ValueError("지원하지 않는 이미지 형식이거나 손상된 파일입니다.")
        return image.astype(np.float32), {
            "모달리티": "PNG/JPEG", "검사일": "", "크기": f"{image.shape[1]} x {image.shape[0]}",
            "반전(MONOCHROME1)": False,
        }

    try:
        import pydicom
        ds = pydicom.dcmread(BytesIO(data))
        image = ds.pixel_array.astype(np.float32)
    except Exception as exc:
        raise ValueError(f"DICOM 파일을 읽을 수 없습니다: {exc}") from exc

    if image.ndim == 3:
        image = image[image.shape[0] // 2]
    if image.ndim != 2:
        raise ValueError("현재 Viewer는 2차원 흑백 영상만 표시할 수 있습니다.")

    image = image * float(ds.get("RescaleSlope", 1)) + float(ds.get("RescaleIntercept", 0))
    return image, {
        "모달리티": str(ds.get("Modality", "")),
        "검사일": str(ds.get("StudyDate", "")),
        "크기": f"{image.shape[1]} x {image.shape[0]}",
        "반전(MONOCHROME1)": ds.get("PhotometricInterpretation", "") == "MONOCHROME1",
    }


def auto_window(image):
    """1~99 백분위수로 기본 Window(center, width)를 계산한다."""
    low, high = np.percentile(image, [1, 99])
    return float((low + high) / 2), float(max(high - low, 1))


def apply_window(image, center, width, invert=False):
    """Window/Level을 0~255 영상으로 변환한다."""
    width = max(float(width), 1e-6)
    low = float(center) - width / 2
    view = np.clip((image - low) / width, 0, 1)
    if invert:
        view = 1 - view
    return (view * 255).astype(np.uint8)


def zoom(image, scale, x_ratio, y_ratio):
    """지정한 중심(0~1)을 기준으로 확대 영역을 잘라낸다."""
    h, w = image.shape[:2]
    scale = max(float(scale), 1.0)
    crop_w, crop_h = max(1, int(w / scale)), max(1, int(h / scale))
    x0 = int(x_ratio * w - crop_w / 2)
    y0 = int(y_ratio * h - crop_h / 2)
    x0 = min(max(x0, 0), w - crop_w)
    y0 = min(max(y0, 0), h - crop_h)
    return image[y0:y0 + crop_h, x0:x0 + crop_w]


def ai_predict(model, gray):
    """TorchXRayVision 사전학습 모델의 소견별 점수를 반환한다."""
    import torch
    x = cv2.resize(gray, (224, 224)).astype(np.float32)
    x = x / 255 * 2048 - 1024
    tensor = torch.from_numpy(x[None, None])
    with torch.no_grad():
        scores = model(tensor)[0]
    return {name: float(score) for name, score in zip(model.pathologies, scores) if name}
