"""히스토그램 계산과 그래프 생성 (원본 vs 처리 결과, 전체 vs ROI)."""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from .io import to_gray  # noqa: E402
from .roi import ROI  # noqa: E402


def compute_histogram(image: np.ndarray, roi: ROI | None = None, bins: int = 256) -> tuple[np.ndarray, np.ndarray]:
    """(counts, bin_edges). 밝기 범위는 항상 0~255 고정이라 영상 간 비교 가능."""
    if not 2 <= bins <= 256:
        raise ValueError("bins 는 2~256 이어야 합니다.")
    g = to_gray(image)
    region = g if roi is None else roi.crop(g)
    return np.histogram(region, bins=bins, range=(0, 256))


def plot_histograms(series: dict[str, np.ndarray], roi: ROI | None = None, bins: int = 64,
                    cumulative: bool = False, title: str | None = None):
    """series = {"Original": img, "CLAHE": img2, ...} 를 한 축에 겹쳐 그린 Figure 반환.

    그래프 라벨은 서버 폰트 유무와 무관하게 깨지지 않도록 영문을 사용한다.
    """
    fig, ax = plt.subplots(figsize=(6.4, 3.4), dpi=110)
    for name, img in series.items():
        counts, edges = compute_histogram(img, roi, bins)
        centers = (edges[:-1] + edges[1:]) / 2
        y = counts.astype(np.float64)
        y = np.cumsum(y) / max(y.sum(), 1) if cumulative else y / max(y.sum(), 1)
        ax.plot(centers, y, lw=1.6, label=name)
        if len(series) == 1:
            ax.fill_between(centers, y, alpha=0.2)
    ax.set_xlim(0, 255)
    ax.set_xlabel("Intensity (0-255)")
    ax.set_ylabel("Cumulative fraction" if cumulative else "Fraction of pixels")
    ax.set_title(title or ("Histogram (ROI)" if roi else "Histogram (whole image)"), fontsize=10)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8)
    fig.tight_layout()
    return fig


def figure_to_png(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()
