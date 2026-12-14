"""PNG/JPEG 폴더(예: Kaggle에서 받은 데이터)로 cases.csv 초안을 만듭니다.

영상이 아주 많을 때는 limit장만 폴더 전체에서 고르게 골라 쓰고,
per_case장씩 묶어 케이스 한 건으로 만듭니다. 출처·라이선스는 직접 확인해서 채워야 합니다.
"""
import csv
from datetime import date
from pathlib import Path

from .dicom_convert import _pick_evenly

EXTENSIONS = (".png", ".jpg", ".jpeg")
COLUMNS = ["case_no", "exam_type", "exam_date", "description", "source", "source_url", "license", "image_files"]


def write_draft_from_images(images_dir, csv_path, exam_type="XR", exam_date=None, per_case=1,
                            limit=20, source="", source_url="", license="", prefix="DEMO"):
    root = Path(images_dir)
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in EXTENSIONS)
    files = _pick_evenly(files, limit)
    exam_date = exam_date or date.today().isoformat()
    per_case = max(1, per_case)
    rows = []
    for start in range(0, len(files), per_case):
        group = files[start:start + per_case]
        folders = {p.parent.name for p in group if p.parent != root}
        description = f"데이터셋 폴더: {', '.join(sorted(folders))}" if folders else "모의 케이스"
        rows.append({
            "case_no": f"{prefix}-{len(rows) + 1:03d}", "exam_type": exam_type, "exam_date": exam_date,
            "description": description[:200], "source": source, "source_url": source_url, "license": license,
            "image_files": ";".join(p.relative_to(root).as_posix() for p in group),
        })
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return rows
