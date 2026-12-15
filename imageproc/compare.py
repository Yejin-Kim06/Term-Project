"""처리 결과 비교: 정량 지표, 알고리즘/파라미터 비교표, 전후 비교 영상.

주의: PSNR/SSIM 은 '원본과 얼마나 비슷한가'를 뜻한다. CLAHE 처럼 일부러 대비를 바꾸는 처리나
이진/경계 출력에서는 값이 낮은 것이 오류가 아니다. 그래서 output 종류를 함께 기록하고
화면/리포트에서 해석 주의 문구를 붙인다. '보기 좋음'만으로 성능을 단정하지 않는다.
"""
from __future__ import annotations

import cv2
import numpy as np
from skimage.metrics import structural_similarity

from .algorithms import apply_algorithm, get_algorithm
from .io import to_gray
from .roi import ROI

INTERPRETATION_NOTE = ("PSNR/SSIM 은 원본과의 유사도입니다. 대비 개선·이진화·경계 추출은 원본과 달라지는 것이 목적이므로 "
                       "낮은 값이 곧 나쁜 결과를 뜻하지 않습니다. 엔트로피·대비·선명도와 함께, 눈으로 확인해 해석하세요.")


def _entropy(g: np.ndarray) -> float:
    p = np.bincount(g.ravel(), minlength=256).astype(np.float64)
    p /= p.sum()
    p = p[p > 0]
    return float(-(p * np.log2(p)).sum())


def _sharpness(g: np.ndarray) -> float:
    """Laplacian 분산 - 클수록 경계·세부가 뚜렷(잡음이 많아도 커지므로 단독 해석 금지)."""
    return float(cv2.Laplacian(g, cv2.CV_64F).var())


def _ssim(a: np.ndarray, b: np.ndarray):
    m = min(a.shape[:2])
    if m < 3:
        return None
    win = min(7, m if m % 2 else m - 1)
    return float(structural_similarity(a, b, win_size=win, data_range=255))


def compare_images(original: np.ndarray, processed: np.ndarray, roi: ROI | None = None) -> dict:
    """같은 크기의 원본/처리 결과 비교 지표(ROI 지정 시 ROI 안에서만 계산)."""
    o, p = to_gray(original), to_gray(processed)
    if o.shape != p.shape:
        raise ValueError(f"원본({o.shape})과 처리 결과({p.shape})의 크기가 다릅니다.")
    if roi is not None:
        o, p = roi.crop(o), roi.crop(p)
    of, pf = o.astype(np.float64), p.astype(np.float64)
    mse = float(np.mean((of - pf) ** 2))
    return {
        "mse": mse,
        "psnr_db": None if mse == 0 else float(10 * np.log10(255.0 ** 2 / mse)),   # None = 동일 영상
        "ssim": _ssim(o, p),
        "mean_orig": float(of.mean()), "mean_proc": float(pf.mean()),
        "std_orig": float(of.std()), "std_proc": float(pf.std()),
        "entropy_orig": _entropy(o), "entropy_proc": _entropy(p),
        "sharpness_orig": _sharpness(o), "sharpness_proc": _sharpness(p),
    }


def compare_algorithms(image: np.ndarray, configs: list[tuple[str, dict | None]], roi: ROI | None = None) -> list[dict]:
    """여러 (알고리즘, 설정값)을 같은 원본/ROI 기준으로 적용해 비교표 행(list[dict])을 만든다.

    개별 설정이 잘못돼도 전체가 중단되지 않고 해당 행에 error 사유를 남긴다(실패 목록).
    """
    rows = []
    for key, params in configs:
        row = {"algorithm": key, "params": dict(params or {}), "error": None}
        try:
            res = apply_algorithm(key, image, params)
            row.update(label=get_algorithm(key).label, params=res.params, output=get_algorithm(key).output,
                       extras=res.extras, **compare_images(image, res.image, roi))
        except ValueError as e:
            row["error"] = str(e)
        rows.append(row)
    return rows


def parameter_sweep(image: np.ndarray, key: str, param: str, values: list, base_params: dict | None = None,
                    roi: ROI | None = None) -> list[dict]:
    """한 파라미터만 바꿔가며 결과 지표를 비교(파라미터 변화에 따른 결과 비교 실험)."""
    configs = [(key, {**(base_params or {}), param: v}) for v in values]
    rows = compare_algorithms(image, configs, roi)
    for r, v in zip(rows, values):
        r["swept_param"], r["swept_value"] = param, v
    return rows


def difference_image(original: np.ndarray, processed: np.ndarray) -> np.ndarray:
    """|원본-처리| 절대 차이(보기 쉽게 최대값 기준 정규화)."""
    d = cv2.absdiff(to_gray(original), to_gray(processed))
    m = int(d.max())
    return d if m == 0 else (d.astype(np.float32) * (255.0 / m)).astype(np.uint8)


def side_by_side(original: np.ndarray, processed: np.ndarray, roi: ROI | None = None,
                 labels=("Original", "Processed")) -> np.ndarray:
    """전후 비교 이미지(BGR, 좌=원본 우=처리). ROI 가 있으면 두 영상 모두에 사각형 표시."""
    def prep(img, text):
        bgr = cv2.cvtColor(to_gray(img), cv2.COLOR_GRAY2BGR)
        if roi is not None:
            roi.validate(bgr.shape)
            cv2.rectangle(bgr, (roi.x, roi.y), (roi.x + roi.w - 1, roi.y + roi.h - 1), (0, 220, 255), 2)
        cv2.putText(bgr, text, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2, cv2.LINE_AA)
        return bgr
    return np.hstack([prep(original, labels[0]), prep(processed, labels[1])])
