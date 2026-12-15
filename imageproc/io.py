"""영상 로딩과 검증.

- 지원 형식: PNG, JPEG, DICOM(.dcm)
- 정상/잘못된 파일을 구분해 ImageLoadError 로 이유를 안내한다.
- 원본 배열은 읽기 전용(writeable=False)으로 반환해 덮어쓰기를 막는다.
- DICOM 은 개인정보(PHI) 태그를 meta 에 싣지 않는다(모의 케이스 원칙).
"""
from __future__ import annotations

import hashlib
import io
import os
from dataclasses import dataclass, field

import cv2
import numpy as np

SUPPORTED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".dcm")
MAX_BYTES = 200 * 1024 * 1024

# meta 에 허용하는 비식별 DICOM 태그(PatientName 등은 일부러 제외)
_SAFE_DICOM_TAGS = ("Modality", "Rows", "Columns", "BitsStored", "PhotometricInterpretation",
                    "PixelSpacing", "NumberOfFrames", "WindowCenter", "WindowWidth")


class ImageLoadError(ValueError):
    """지원하지 않거나 손상된 영상일 때 발생. 메시지는 사용자에게 그대로 보여줄 수 있다."""


@dataclass(frozen=True)
class LoadedImage:
    pixels: np.ndarray          # uint8, (H,W) 또는 (H,W,3[BGR]) - 읽기 전용
    source_format: str          # "png" | "jpeg" | "dicom"
    filename: str
    sha256: str                 # 원본 바이트 해시 - 결과가 어느 영상에서 나왔는지 추적
    meta: dict = field(default_factory=dict)

    @property
    def shape(self):
        return self.pixels.shape


def window_to_uint8(arr: np.ndarray, center: float | None = None, width: float | None = None) -> np.ndarray:
    """HU/원시 값을 윈도우(center,width)로 0~255 변환. 지정이 없으면 1~99 백분위 사용."""
    a = arr.astype(np.float64)
    if center is None or width is None or width <= 0:
        lo, hi = np.percentile(a, [1, 99])
        if hi <= lo:
            lo, hi = float(a.min()), float(a.max())
    else:
        lo, hi = center - width / 2.0, center + width / 2.0
    if hi <= lo:
        return np.zeros(a.shape, np.uint8)
    out = np.clip((a - lo) / (hi - lo), 0, 1) * 255.0
    return np.rint(out).astype(np.uint8)


def to_gray(img: np.ndarray) -> np.ndarray:
    """컬러(BGR)면 그레이스케일로, 이미 2차원이면 그대로(복사 없이) 반환."""
    if img.ndim == 2:
        return img
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def _first(v):
    try:
        return float(v[0]) if hasattr(v, "__len__") and not isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        return None


def _load_dicom(data: bytes, frame: int) -> tuple[np.ndarray, dict]:
    try:
        import pydicom
    except ImportError as e:  # pragma: no cover
        raise ImageLoadError("DICOM 처리를 위해 pydicom 설치가 필요합니다.") from e
    try:
        ds = pydicom.dcmread(io.BytesIO(data), force=False)
        arr = ds.pixel_array
    except Exception as e:
        raise ImageLoadError(f"DICOM 파일을 읽을 수 없습니다: {type(e).__name__}") from e

    nframes = int(getattr(ds, "NumberOfFrames", 1) or 1)
    if nframes > 1 or (arr.ndim == 3 and arr.shape[-1] not in (3, 4) and getattr(ds, "SamplesPerPixel", 1) == 1):
        if not 0 <= frame < arr.shape[0]:
            raise ImageLoadError(f"프레임 번호가 범위를 벗어났습니다 (0~{arr.shape[0] - 1}).")
        arr = arr[frame]

    if getattr(ds, "SamplesPerPixel", 1) == 3:  # 컬러 DICOM: RGB -> BGR
        arr = np.clip(arr, 0, 255).astype(np.uint8)
        if getattr(ds, "PhotometricInterpretation", "RGB") == "RGB":
            arr = arr[..., ::-1]
        pixels = np.ascontiguousarray(arr)
    else:
        slope = float(getattr(ds, "RescaleSlope", 1) or 1)
        intercept = float(getattr(ds, "RescaleIntercept", 0) or 0)
        hu = arr.astype(np.float64) * slope + intercept
        pixels = window_to_uint8(hu, _first(getattr(ds, "WindowCenter", None)),
                                 _first(getattr(ds, "WindowWidth", None)))
        if getattr(ds, "PhotometricInterpretation", "") == "MONOCHROME1":
            pixels = 255 - pixels  # MONOCHROME1 은 값이 클수록 어두움 -> 반전

    meta = {}
    for tag in _SAFE_DICOM_TAGS:
        if hasattr(ds, tag):
            v = getattr(ds, tag)
            meta[tag] = [float(x) for x in v] if tag == "PixelSpacing" else (
                v if isinstance(v, (int, float, str)) else str(v))
    return pixels, meta


def load_image(data: bytes, filename: str, frame: int = 0) -> LoadedImage:
    """바이트와 파일명으로 영상을 읽는다. 실패 시 이유가 담긴 ImageLoadError."""
    if not data:
        raise ImageLoadError("빈 파일입니다.")
    if len(data) > MAX_BYTES:
        raise ImageLoadError("파일이 너무 큽니다 (최대 200MB).")
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ImageLoadError(f"지원하지 않는 형식입니다: '{ext or '확장자 없음'}' "
                             f"(지원: PNG, JPEG, DICOM)")

    meta: dict = {}
    if ext == ".dcm":
        pixels, meta = _load_dicom(data, frame)
        fmt = "dicom"
    else:
        pixels = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        if pixels is None:
            raise ImageLoadError("영상으로 디코딩할 수 없는 손상된 파일입니다.")
        if pixels.dtype != np.uint8:  # 16bit PNG 등
            pixels = window_to_uint8(pixels)
        if pixels.ndim == 3 and pixels.shape[2] == 4:  # 알파 제거
            pixels = pixels[..., :3]
        elif pixels.ndim == 3 and pixels.shape[2] == 2:
            pixels = pixels[..., 0]
        fmt = "png" if ext == ".png" else "jpeg"

    if pixels.ndim not in (2, 3) or min(pixels.shape[:2]) < 8:
        raise ImageLoadError("영상 크기가 너무 작거나 형태가 올바르지 않습니다.")

    pixels = np.ascontiguousarray(pixels)
    pixels.setflags(write=False)
    meta.update(height=int(pixels.shape[0]), width=int(pixels.shape[1]),
                channels=1 if pixels.ndim == 2 else int(pixels.shape[2]))
    return LoadedImage(pixels=pixels, source_format=fmt, filename=os.path.basename(filename),
                       sha256=hashlib.sha256(data).hexdigest(), meta=meta)
