"""합성 모의 영상(팬텀) 생성 - 실제 환자정보가 없는 교육용 샘플.

밝기·잡음 조건이 다른 영상을 같은 원본에서 만들어, 알고리즘 비교 실험(과제 안내문 5쪽)에 사용한다.
"""
from __future__ import annotations

import cv2
import numpy as np

SIZE = 256
LESION_ROI = (148, 98, 44, 44)    # (x, y, w, h) - 밝은 병변 원판을 포함하는 사각형
CONDITIONS = ("normal", "dark", "bright", "low_contrast", "gaussian_noise", "salt_pepper")


def make_phantom() -> np.ndarray:
    """모의 단면: 몸통 타원 + 밝은 병변 + 어두운 낭종 + 미세 점 + 가는 선 구조."""
    img = np.full((SIZE, SIZE), 25, np.float32)
    cv2.ellipse(img, (128, 128), (105, 90), 0, 0, 360, 105, -1)
    yy = np.linspace(-12, 12, SIZE, dtype=np.float32)[:, None]
    img += yy * (img > 50)                               # 완만한 밝기 기울기
    cv2.circle(img, (170, 120), 22, 175, -1)             # 밝은 병변
    cv2.circle(img, (90, 150), 18, 55, -1)               # 어두운 낭종
    for x, y in [(110, 90), (125, 100), (135, 85), (100, 120)]:
        cv2.circle(img, (x, y), 2, 190, -1)              # 미세 점(작은 세부)
    cv2.line(img, (60, 110), (120, 190), 150, 1)         # 가는 선
    img = cv2.GaussianBlur(img, (0, 0), 1.2)
    return np.clip(img, 0, 255).astype(np.uint8)


def make_condition(base: np.ndarray, condition: str, seed: int = 0) -> np.ndarray:
    """조건별 변형. seed 고정으로 재현 가능."""
    if condition not in CONDITIONS:
        raise ValueError(f"알 수 없는 조건: {condition} (가능: {CONDITIONS})")
    rng = np.random.default_rng(seed)
    f = base.astype(np.float32)
    if condition == "dark":
        f = f * 0.4
    elif condition == "bright":
        f = f * 0.8 + 90
    elif condition == "low_contrast":
        f = (f - 128) * 0.35 + 128
    elif condition == "gaussian_noise":
        f = f + rng.normal(0, 20, f.shape)
    elif condition == "salt_pepper":
        m = rng.random(f.shape)
        f[m < 0.025] = 0
        f[m > 0.975] = 255
    return np.clip(f, 0, 255).astype(np.uint8)


FOLLOWUP_ROI = (136, 86, 68, 68)   # 두 시점의 병변이 모두 들어가는 ROI (x, y, w, h)


def make_followup_pair(seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """경과 영상 비교용 모의 시점 쌍: t1 은 병변이 커지고(반지름 22→28), 전체 밝기가 약간 다르며 잡음이 있다."""
    t0 = make_phantom()
    img = np.full((SIZE, SIZE), 25, np.float32)
    cv2.ellipse(img, (128, 128), (105, 90), 0, 0, 360, 105, -1)
    yy = np.linspace(-12, 12, SIZE, dtype=np.float32)[:, None]
    img += yy * (img > 50)
    cv2.circle(img, (170, 120), 28, 175, -1)
    cv2.circle(img, (90, 150), 18, 55, -1)
    for x, y in [(110, 90), (125, 100), (135, 85), (100, 120)]:
        cv2.circle(img, (x, y), 2, 190, -1)
    cv2.line(img, (60, 110), (120, 190), 150, 1)
    img = cv2.GaussianBlur(img, (0, 0), 1.2) + 6          # 촬영 조건 차이 모사(밝기 +6)
    img += np.random.default_rng(seed).normal(0, 4, img.shape)
    return t0, np.clip(img, 0, 255).astype(np.uint8)
