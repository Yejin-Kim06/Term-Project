"""영상처리 알고리즘 레지스트리.

모든 알고리즘은 같은 형태로 등록된다:  key / 목적 / 파라미터 스펙(ParamSpec) / 함수.
- UI 는 ParamSpec 으로 슬라이더를 자동 생성한다(설정값 조절).
- 입력 영상은 절대 수정하지 않는다(항상 새 배열 반환).
- 잘못된 설정값은 ParameterError 로 사유를 알려준다.

알고리즘 분류(과제 안내문 기준, '서로 다른 처리 방법 3종 이상'):
  contrast  : CLAHE, 히스토그램 평활화, 감마 보정
  denoise   : Gaussian, Median, Bilateral
  segment   : 수동 Threshold, Otsu
  edge      : Sobel, Canny
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import cv2
import numpy as np

from .io import to_gray


class ParameterError(ValueError):
    """설정값이 범위를 벗어나거나 형식이 틀렸을 때."""


@dataclass(frozen=True)
class ParamSpec:
    name: str
    label: str
    kind: str                   # "int" | "float" | "bool"
    default: float | int | bool
    min: float | None = None
    max: float | None = None
    step: float | None = None
    odd: bool = False           # 커널 크기처럼 홀수여야 하는 값
    help: str = ""


@dataclass(frozen=True)
class Algorithm:
    key: str
    label: str
    category: str               # contrast | denoise | segment | edge
    purpose: str                # 처리 목적(보고서/화면 설명)
    output: str                 # "image"(밝기 영상) | "binary"(이진/경계) - 비교 지표 해석에 사용
    params: tuple[ParamSpec, ...]
    func: Callable
    library: str = "OpenCV"


@dataclass
class ProcessResult:
    image: np.ndarray           # uint8 2D
    algorithm: str
    params: dict
    extras: dict = field(default_factory=dict)   # 예: Otsu 가 찾은 임계값


# --------------------------------------------------------------------------- 알고리즘 본체
def _clahe(img, clip_limit, tile_grid):
    c = cv2.createCLAHE(clipLimit=float(clip_limit), tileGridSize=(int(tile_grid), int(tile_grid)))
    return c.apply(img), {}


def _hist_eq(img):
    return cv2.equalizeHist(img), {}


def _gamma(img, gamma):
    lut = (np.power(np.arange(256) / 255.0, 1.0 / float(gamma)) * 255.0).round().astype(np.uint8)
    return cv2.LUT(img, lut), {}


def _gaussian(img, ksize, sigma):
    return cv2.GaussianBlur(img, (int(ksize), int(ksize)), float(sigma)), {}


def _median(img, ksize):
    return cv2.medianBlur(img, int(ksize)), {}


def _bilateral(img, d, sigma_color, sigma_space):
    return cv2.bilateralFilter(img, int(d), float(sigma_color), float(sigma_space)), {}


def _threshold(img, threshold, invert):
    mode = cv2.THRESH_BINARY_INV if invert else cv2.THRESH_BINARY
    _, out = cv2.threshold(img, float(threshold), 255, mode)
    return out, {"threshold": float(threshold)}


def _otsu(img, blur_ksize, invert):
    src = cv2.GaussianBlur(img, (int(blur_ksize), int(blur_ksize)), 0) if int(blur_ksize) > 1 else img
    mode = cv2.THRESH_BINARY_INV if invert else cv2.THRESH_BINARY
    t, out = cv2.threshold(src, 0, 255, mode | cv2.THRESH_OTSU)
    return out, {"threshold": float(t)}


def _sobel(img, ksize, gain):
    gx = cv2.Sobel(img, cv2.CV_32F, 1, 0, ksize=int(ksize))
    gy = cv2.Sobel(img, cv2.CV_32F, 0, 1, ksize=int(ksize))
    mag = np.hypot(gx, gy)
    m = mag.max()
    mag = mag / m * 255.0 if m > 0 else mag
    return np.clip(mag * float(gain), 0, 255).astype(np.uint8), {}


def _canny(img, low, high, blur_ksize):
    src = cv2.GaussianBlur(img, (int(blur_ksize), int(blur_ksize)), 0) if int(blur_ksize) > 1 else img
    return cv2.Canny(src, float(low), float(high)), {}


_INV = ParamSpec("invert", "반전", "bool", False, help="결과의 흑/백을 뒤집습니다.")

ALGORITHMS: dict[str, Algorithm] = {a.key: a for a in [
    Algorithm("clahe", "CLAHE (적응형 히스토그램 평활화)", "contrast",
              "국소 영역별로 대비를 높여 어두운 부위의 세부 구조를 드러낸다.", "image",
              (ParamSpec("clip_limit", "Clip limit", "float", 2.0, 1.0, 10.0, 0.5, help="클수록 대비 강조↑, 잡음도 증폭"),
               ParamSpec("tile_grid", "타일 격자 수", "int", 8, 2, 16, 1, help="영상을 N×N 타일로 나눠 각각 평활화")),
              _clahe),
    Algorithm("hist_eq", "히스토그램 평활화 (전역)", "contrast",
              "전체 밝기 분포를 고르게 펴서 대비를 키운다. 설정값 없음.", "image", (), _hist_eq),
    Algorithm("gamma", "감마 보정", "contrast",
              "비선형 밝기 변환. γ>1 이면 밝게, γ<1 이면 어둡게.", "image",
              (ParamSpec("gamma", "감마(γ)", "float", 1.5, 0.2, 5.0, 0.1),), _gamma),
    Algorithm("gaussian", "Gaussian 필터", "denoise",
              "가우시안 가중 평균으로 잡음을 줄인다(경계도 함께 흐려짐).", "image",
              (ParamSpec("ksize", "커널 크기", "int", 5, 3, 31, 2, odd=True),
               ParamSpec("sigma", "σ (0=자동)", "float", 0.0, 0.0, 10.0, 0.5)), _gaussian),
    Algorithm("median", "Median 필터", "denoise",
              "이웃 화소의 중앙값으로 대체. 점잡음(salt&pepper)에 강하고 경계를 비교적 보존.", "image",
              (ParamSpec("ksize", "커널 크기", "int", 5, 3, 31, 2, odd=True),), _median),
    Algorithm("bilateral", "Bilateral 필터", "denoise",
              "거리+밝기 차이를 함께 고려해 경계는 유지하면서 평활화.", "image",
              (ParamSpec("d", "이웃 지름 d", "int", 9, 3, 25, 2, odd=True),
               ParamSpec("sigma_color", "σ color", "float", 75.0, 5.0, 200.0, 5.0),
               ParamSpec("sigma_space", "σ space", "float", 75.0, 5.0, 200.0, 5.0)), _bilateral),
    Algorithm("threshold", "Thresholding (수동 임계값)", "segment",
              "임계값 기준으로 영상을 이진화해 영역을 분리한다.", "binary",
              (ParamSpec("threshold", "임계값", "int", 128, 0, 255, 1), _INV), _threshold),
    Algorithm("otsu", "Otsu 자동 임계값", "segment",
              "클래스 간 분산이 최대가 되는 임계값을 자동 계산해 이진화.", "binary",
              (ParamSpec("blur_ksize", "사전 블러 커널(1=없음)", "int", 5, 1, 31, 2, odd=True), _INV), _otsu),
    Algorithm("sobel", "Sobel 경계", "edge",
              "x/y 기울기 크기로 경계 강도를 표시한다.", "binary",
              (ParamSpec("ksize", "커널 크기", "int", 3, 1, 7, 2, odd=True),
               ParamSpec("gain", "표시 이득", "float", 1.0, 0.5, 5.0, 0.5)), _sobel),
    Algorithm("canny", "Canny 경계", "edge",
              "블러 → 기울기 → 비최대 억제 → 이중 임계값으로 얇은 경계선을 추출.", "binary",
              (ParamSpec("low", "하한 임계값", "int", 50, 0, 255, 1),
               ParamSpec("high", "상한 임계값", "int", 150, 0, 255, 1),
               ParamSpec("blur_ksize", "사전 블러 커널(1=없음)", "int", 5, 1, 31, 2, odd=True)), _canny),
]}

CATEGORY_LABELS = {"contrast": "명암·분포 조정", "denoise": "노이즈·평활화", "segment": "영역 추출", "edge": "경계 추출"}


# --------------------------------------------------------------------------- 공개 API
def list_algorithms() -> list[Algorithm]:
    return list(ALGORITHMS.values())


def get_algorithm(key: str) -> Algorithm:
    try:
        return ALGORITHMS[key]
    except KeyError:
        raise ParameterError(f"알 수 없는 알고리즘: '{key}' (사용 가능: {', '.join(ALGORITHMS)})") from None


def default_params(key: str) -> dict:
    return {p.name: p.default for p in get_algorithm(key).params}


def validate_params(key: str, params: dict | None) -> dict:
    """기본값을 채우고 범위·형식을 검사한 설정값을 반환한다."""
    algo = get_algorithm(key)
    params = dict(params or {})
    unknown = set(params) - {p.name for p in algo.params}
    if unknown:
        raise ParameterError(f"{algo.label}: 알 수 없는 설정값 {sorted(unknown)}")
    out = {}
    for spec in algo.params:
        v = params.get(spec.name, spec.default)
        if spec.kind == "bool":
            out[spec.name] = bool(v)
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float, np.integer, np.floating)) or not np.isfinite(v):
            raise ParameterError(f"{algo.label}: '{spec.label}' 값이 숫자가 아닙니다: {v!r}")
        if spec.kind == "int":
            if float(v) != int(v):
                raise ParameterError(f"{algo.label}: '{spec.label}' 는 정수여야 합니다: {v}")
            v = int(v)
        else:
            v = float(v)
        if spec.min is not None and v < spec.min or spec.max is not None and v > spec.max:
            raise ParameterError(f"{algo.label}: '{spec.label}' 는 {spec.min}~{spec.max} 범위여야 합니다 (입력 {v}).")
        if spec.odd and v % 2 == 0:
            raise ParameterError(f"{algo.label}: '{spec.label}' 는 홀수여야 합니다 (입력 {v}).")
        out[spec.name] = v
    if key == "canny" and out["low"] >= out["high"]:
        raise ParameterError("Canny: 하한 임계값은 상한 임계값보다 작아야 합니다.")
    return out


def apply_algorithm(key: str, image: np.ndarray, params: dict | None = None) -> ProcessResult:
    """image(uint8, 2D 또는 BGR)에 알고리즘을 적용한다. 입력은 변경되지 않는다."""
    if not isinstance(image, np.ndarray) or image.dtype != np.uint8 or image.ndim not in (2, 3) or image.size == 0:
        raise ParameterError("처리할 영상이 올바르지 않습니다 (uint8 2D/3D 배열 필요).")
    algo = get_algorithm(key)
    p = validate_params(key, params)
    gray = np.array(to_gray(image), copy=True)
    result, extras = algo.func(gray, **p)
    return ProcessResult(image=np.ascontiguousarray(result), algorithm=key, params=p, extras=extras)
