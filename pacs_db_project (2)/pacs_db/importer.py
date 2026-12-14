"""CSV와 영상 폴더로 케이스·영상을 한 번에 등록합니다.

CSV 열: case_no, exam_type, exam_date, description, source, source_url, license, image_files
  image_files: 영상 폴더 안의 파일 이름을 세미콜론(;)으로 구분  예) a.png;b.png
같은 파일을 다시 실행해도 이미 등록된 케이스·영상은 건너뛰므로 여러 번 실행해도 안전합니다.
"""
import csv
import hashlib
from pathlib import Path

from .errors import Duplicate, InvalidInput

REQUIRED = ("case_no", "exam_type", "exam_date")


def import_cases(db, uid, csv_path, images_dir):
    images_dir = Path(images_dir)
    with open(csv_path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [name for name in REQUIRED if name not in (reader.fieldnames or [])]
        if missing:
            raise InvalidInput(f"CSV에 필요한 열이 없습니다: {', '.join(missing)}")
        return [_import_row(db, uid, row, images_dir, line)
                for line, row in enumerate(reader, start=2)]


def _import_row(db, uid, row, images_dir, line):
    case_no = (row.get("case_no") or "").strip()
    result = {"line": line, "case_no": case_no, "case": "failed",
              "images_added": 0, "images_skipped": 0, "errors": []}
    try:
        try:
            db.create_case(uid, case_no, (row.get("exam_type") or "").strip(),
                           (row.get("exam_date") or "").strip(),
                           row.get("description") or "", row.get("source") or "",
                           row.get("source_url") or "", row.get("license") or "")
            result["case"] = "created"
        except Duplicate:
            db.get_case(uid, case_no)  # 내가 볼 수 있는 케이스인지 확인
            result["case"] = "existing"
    except Exception as error:  # 한 줄이 실패해도 다음 줄을 계속 처리합니다.
        result["errors"].append(str(error))
        return result

    names = [name.strip() for name in (row.get("image_files") or "").split(";") if name.strip()]
    known = set()
    if names:
        try:
            known = {image["sha256"] for image in db.list_images(uid, case_no)}
        except Exception as error:
            result["errors"].append(str(error))
            return result
    for name in names:
        path = images_dir / name
        if not path.is_file():
            result["errors"].append(f"{name}: 파일을 찾을 수 없습니다.")
            continue
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() in known:
            result["images_skipped"] += 1
            continue
        try:
            db.add_image(uid, case_no, name, data)
            result["images_added"] += 1
        except Exception as error:
            result["errors"].append(f"{name}: {error}")
    return result


def format_report(report):
    lines = []
    for item in report:
        mark = "실패" if item["case"] == "failed" else ("새로 등록" if item["case"] == "created" else "이미 있음")
        lines.append(f'[{item["line"]}행] {item["case_no"] or "(ID 없음)"}: 케이스 {mark}, '
                     f'영상 추가 {item["images_added"]}장, 건너뜀 {item["images_skipped"]}장')
        lines.extend(f"    - 문제: {message}" for message in item["errors"])
    total_images = sum(item["images_added"] for item in report)
    problems = sum(len(item["errors"]) for item in report)
    lines.append(f"합계: 케이스 {len(report)}건 처리, 영상 {total_images}장 추가, 문제 {problems}건")
    return "\n".join(lines)
