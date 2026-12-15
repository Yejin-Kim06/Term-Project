"""이미지 뷰어 계산 함수 (화면 코드와 분리해서 테스트할 수 있게 함)."""
from io import BytesIO

import cv2
import numpy as np
import pydicom


def load_dicom(data):
    """영상 바이트를 읽어 (픽셀 배열, 정보)를 돌려준다. DICOM이 아니면 PNG/JPEG로 읽는다."""
    if data[128:132] != b"DICM":                       # DICOM 파일은 128번째 바이트부터 'DICM'
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        return image.astype(np.float32), {"모달리티": "PNG/JPEG", "검사일": "",
                                          "크기": f"{image.shape[1]} x {image.shape[0]}",
                                          "반전(MONOCHROME1)": False}
    ds = pydicom.dcmread(BytesIO(data))
    image = ds.pixel_array.astype(np.float32)
    if image.ndim == 3:                      # 여러 프레임이면 가운데 한 장만 사용
        image = image[image.shape[0] // 2]
    slope = float(ds.get("RescaleSlope", 1))
    intercept = float(ds.get("RescaleIntercept", 0))
    image = image * slope + intercept        # CT라면 HU 값이 됨
    info = {
        "모달리티": str(ds.get("Modality", "")),
        "검사일": str(ds.get("StudyDate", "")),
        "크기": f"{image.shape[1]} x {image.shape[0]}",
        "반전(MONOCHROME1)": ds.get("PhotometricInterpretation", "") == "MONOCHROME1",
    }
    return image, info


def auto_window(image):
    """1~99% 밝기 구간으로 기본 Window(center, width)를 정한다."""
    low, high = np.percentile(image, [1, 99])
    return float((low + high) / 2), float(max(high - low, 1))


def apply_window(image, center, width, invert=False):
    """Window/Level: [center-width/2, center+width/2] 구간을 0~255로 펼친다."""
    low = center - width / 2
    view = np.clip((image - low) / width, 0, 1)
    if invert:
        view = 1 - view
    return (view * 255).astype(np.uint8)


def zoom(image, scale, x_ratio, y_ratio):
    """scale배 확대: 화면 중심(x_ratio, y_ratio: 0~1) 주변을 잘라 낸다."""
    h, w = image.shape[:2]
    crop_w, crop_h = int(w / scale), int(h / scale)
    x0 = int(x_ratio * w - crop_w / 2)
    y0 = int(y_ratio * h - crop_h / 2)
    x0 = min(max(x0, 0), w - crop_w)         # 영상 밖으로 나가지 않게
    y0 = min(max(y0, 0), h - crop_h)
    return image[y0:y0 + crop_h, x0:x0 + crop_w]


def ai_predict(model, gray):
    """사전학습 흉부 X-ray 모델(TorchXRayVision)로 소견별 점수를 구한다.

    입력: 0~255 흑백 영상 → 224x224, 값 범위 [-1024, 1024]로 바꿔서 넣는다.
    """
    import torch
    x = cv2.resize(gray, (224, 224)).astype(np.float32)
    x = x / 255 * 2048 - 1024
    x = torch.from_numpy(x[None, None])                          # [1, 1, 224, 224]
    with torch.no_grad():
        scores = model(x)[0]
    return {name: float(score) for name, score in zip(model.pathologies, scores) if name}
