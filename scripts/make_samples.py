"""합성 모의 샘플(PNG)을 samples/ 에 생성한다.   python scripts/make_samples.py"""
import pathlib
import sys

import cv2

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from imageproc.synthetic import CONDITIONS, make_condition, make_followup_pair, make_phantom  # noqa: E402

out = pathlib.Path(__file__).resolve().parents[1] / "samples"
out.mkdir(exist_ok=True)
base = make_phantom()
for c in CONDITIONS:
    cv2.imwrite(str(out / f"phantom_{c}.png"), make_condition(base, c))
t0, t1 = make_followup_pair()
cv2.imwrite(str(out / "followup_t0.png"), t0)
cv2.imwrite(str(out / "followup_t1.png"), t1)
print(f"{len(CONDITIONS) + 2}개 샘플 저장 -> {out}")
