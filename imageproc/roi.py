"""관심 영역(ROI) 선택과 통계.

ROI 는 직사각형 (x, y, w, h) - 좌상단 기준, 화소 단위. 잘못된 ROI 는 ROIError 로 사유 안내.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import cv2
import numpy as np

from .io import to_gray


class ROIError(ValueError):
    pass


@dataclass(frozen=True)
class ROI:
    x: int
    y: int
    w: int
    h: int

    @classmethod
    def from_corners(cls, x1, y1, x2, y2) -> "ROI":
        """두 모서리 좌표(순서 무관)로 ROI 생성."""
        return cls(int(min(x1, x2)), int(min(y1, y2)), int(abs(x2 - x1)), int(abs(y2 - y1)))

    @property
    def area(self) -> int:
        return self.w * self.h

    def validate(self, shape) -> "ROI":
        H, W = shape[:2]
        for name, v in (("x", self.x), ("y", self.y), ("w", self.w), ("h", self.h)):
            if isinstance(v, bool) or not isinstance(v, (int, np.integer)):
                raise ROIError(f"ROI {name} 값이 정수가 아닙니다: {v!r}")
        if self.w <= 0 or self.h <= 0:
            raise ROIError("ROI 의 너비와 높이는 1 이상이어야 합니다.")
        if self.x < 0 or self.y < 0 or self.x + self.w > W or self.y + self.h > H:
            raise ROIError(f"ROI 가 영상 범위({W}×{H})를 벗어났습니다: x={self.x}, y={self.y}, w={self.w}, h={self.h}")
        return self

    def to_dict(self) -> dict:
        return {k: int(v) for k, v in asdict(self).items()}

    def crop(self, image: np.ndarray) -> np.ndarray:
        self.validate(image.shape)
        return image[self.y:self.y + self.h, self.x:self.x + self.w]


def roi_stats(image: np.ndarray, roi: ROI | None = None) -> dict:
    """ROI(없으면 전체)의 평균·표준편차·분산·최소·최대·중앙값·면적. 값은 JSON 직렬화 가능."""
    g = to_gray(image)
    region = g if roi is None else roi.crop(g)
    f = region.astype(np.float64)
    out = {
        "mean": float(f.mean()), "std": float(f.std()), "variance": float(f.var()),
        "min": int(region.min()), "max": int(region.max()), "median": float(np.median(f)),
        "area_px": int(region.size),
    }
    out["roi"] = roi.to_dict() if roi is not None else {"x": 0, "y": 0, "w": int(g.shape[1]), "h": int(g.shape[0])}
    return out


def draw_roi(image: np.ndarray, roi: ROI | None, color=(0, 220, 255), thickness: int = 2) -> np.ndarray:
    """화면 표시용 - ROI 사각형을 그린 BGR 복사본(원본 불변)."""
    bgr = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR) if image.ndim == 2 else image.copy()
    if roi is not None:
        roi.validate(image.shape)
        cv2.rectangle(bgr, (roi.x, roi.y), (roi.x + roi.w - 1, roi.y + roi.h - 1), color, thickness)
    return bgr
