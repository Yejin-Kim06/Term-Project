"""비교 실험 - 밝기·잡음 조건이 다른 같은 원본에 알고리즘/파라미터를 적용해 결과를 기록한다.

산출물(results/): experiment_results.csv, experiment_summary.md, fig_denoise.png, fig_contrast.png, fig_sweep.png
실행:  python scripts/run_experiments.py
* 잡음 제거는 '깨끗한 원본(normal)'을 알고 있으므로 처리 결과를 정답과 직접 비교(PSNR/SSIM vs clean)할 수 있다.
"""
import csv
import pathlib
import sys

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from imageproc.algorithms import apply_algorithm  # noqa: E402
from imageproc.compare import compare_images, parameter_sweep  # noqa: E402
from imageproc.roi import ROI, roi_stats  # noqa: E402
from imageproc.synthetic import CONDITIONS, LESION_ROI, make_condition, make_phantom  # noqa: E402

OUT = ROOT / "results"
OUT.mkdir(exist_ok=True)
clean = make_phantom()
imgs = {c: make_condition(clean, c) for c in CONDITIONS}
roi = ROI(*LESION_ROI)

DENOISE = [("gaussian", {"ksize": 5, "sigma": 0.0}), ("median", {"ksize": 5}), ("bilateral", {"d": 9, "sigma_color": 75.0, "sigma_space": 75.0})]
CONTRAST = [("hist_eq", {}), ("clahe", {"clip_limit": 2.0, "tile_grid": 8}), ("gamma", {"gamma": 1.8})]
SEGEDGE = [("otsu", {}), ("canny", {"low": 50, "high": 150, "blur_ksize": 5}), ("sobel", {"ksize": 3, "gain": 1.0})]

rows = []
for cond, img in imgs.items():
    for key, p in DENOISE + CONTRAST + SEGEDGE:
        res = apply_algorithm(key, img, p)
        m = compare_images(img, res.image, roi)
        st = roi_stats(res.image, roi)
        row = {"condition": cond, "algorithm": key, "params": str(res.params),
               "roi_mean": round(st["mean"], 2), "roi_std": round(st["std"], 2),
               "psnr_vs_input": "" if m["psnr_db"] is None else round(m["psnr_db"], 2),
               "ssim_vs_input": "" if m["ssim"] is None else round(m["ssim"], 3),
               "entropy": round(m["entropy_proc"], 3), "sharpness": round(m["sharpness_proc"], 1)}
        if key in ("gaussian", "median", "bilateral"):   # 정답(clean) 대비
            mc = compare_images(clean, res.image)
            row["psnr_vs_clean"], row["ssim_vs_clean"] = round(mc["psnr_db"], 2), round(mc["ssim"], 3)
        rows.append(row)

cols = ["condition", "algorithm", "params", "roi_mean", "roi_std", "psnr_vs_input", "ssim_vs_input",
        "entropy", "sharpness", "psnr_vs_clean", "ssim_vs_clean"]
with open(OUT / "experiment_results.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=cols)
    w.writeheader()
    w.writerows(rows)

# 잡음 제거 정답 대비 비교(가우시안 잡음 / 점잡음 / 잡음 없음 기준선)
md = ["# 비교 실험 요약 (자동 생성)", "", "합성 팬텀 256×256, 병변 ROI = " + str(LESION_ROI) + " (x,y,w,h). 전체 값은 experiment_results.csv.", "",
      "## 잡음 제거: 깨끗한 원본 대비 PSNR(dB) / SSIM", "",
      "| 입력 조건 | 처리 안 함 | Gaussian 5 | Median 5 | Bilateral 9 |", "|---|---|---|---|---|"]
for cond in ("normal", "gaussian_noise", "salt_pepper"):
    base = compare_images(clean, imgs[cond])
    cells = [f"{base['psnr_db']:.2f} / {base['ssim']:.3f}" if base["psnr_db"] is not None else "∞ / 1.000"]
    for key in ("gaussian", "median", "bilateral"):
        r = next(x for x in rows if x["condition"] == cond and x["algorithm"] == key)
        cells.append(f"{r['psnr_vs_clean']} / {r['ssim_vs_clean']}")
    md.append(f"| {cond} | " + " | ".join(cells) + " |")

# 파라미터 스윕: 가우시안 커널 크기 / CLAHE clip limit
sw_g = parameter_sweep(imgs["gaussian_noise"], "gaussian", "ksize", [3, 5, 9, 15, 21], {"sigma": 0.0}, roi)
sw_g = [{**r, "psnr_clean": compare_images(clean, apply_algorithm("gaussian", imgs["gaussian_noise"], r["params"]).image)["psnr_db"]} for r in sw_g]
sw_c = parameter_sweep(imgs["low_contrast"], "clahe", "clip_limit", [1.0, 2.0, 4.0, 8.0], {"tile_grid": 8}, roi)
md += ["", "## 파라미터 스윕", "", "### Gaussian ksize (gaussian_noise 입력, 정답 대비 PSNR)", "", "| ksize | PSNR vs clean | ROI 표준편차 |", "|---|---|---|"]
for r in sw_g:
    md.append(f"| {r['swept_value']} | {r['psnr_clean']:.2f} | {roi_stats(apply_algorithm('gaussian', imgs['gaussian_noise'], r['params']).image, roi)['std']:.2f} |")
md += ["", "### CLAHE clip_limit (low_contrast 입력)", "", "| clip_limit | 전체 엔트로피 | 선명도 |", "|---|---|---|"]
for r in sw_c:
    md.append(f"| {r['swept_value']} | {r['entropy_proc']:.3f} | {r['sharpness_proc']:.1f} |")
(OUT / "experiment_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def grid(items, title, fname, ncols):
    n = len(items)
    nrows = int(np.ceil(n / ncols))
    fig, axs = plt.subplots(nrows, ncols, figsize=(2.6 * ncols, 2.7 * nrows), dpi=110)
    for ax in np.atleast_1d(axs).ravel():
        ax.axis("off")
    for ax, (name, im) in zip(np.atleast_1d(axs).ravel(), items):
        ax.imshow(im, cmap="gray", vmin=0, vmax=255)
        ax.add_patch(plt.Rectangle((roi.x, roi.y), roi.w, roi.h, fill=False, ec="yellow", lw=1))
        ax.set_title(name, fontsize=8)
    fig.suptitle(title, fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / fname)
    plt.close(fig)


g = imgs["gaussian_noise"]
grid([("clean", clean), ("gaussian noise", g)] + [(k, apply_algorithm(k, g, p).image) for k, p in DENOISE],
     "Denoising on gaussian-noise input (yellow = ROI)", "fig_denoise.png", 5)
lc = imgs["low_contrast"]
grid([("low contrast", lc)] + [(k, apply_algorithm(k, lc, p).image) for k, p in CONTRAST],
     "Contrast adjustment on low-contrast input", "fig_contrast.png", 4)
fig, ax = plt.subplots(figsize=(5.5, 3.3), dpi=110)
ax.plot([r["swept_value"] for r in sw_g], [r["psnr_clean"] for r in sw_g], "o-")
ax.set_xlabel("Gaussian kernel size")
ax.set_ylabel("PSNR vs clean (dB)")
ax.set_title("Gaussian ksize sweep (noisy input)", fontsize=10)
ax.grid(alpha=.3)
fig.tight_layout()
fig.savefig(OUT / "fig_sweep.png")
print((OUT / "experiment_summary.md").read_text(encoding="utf-8"))
