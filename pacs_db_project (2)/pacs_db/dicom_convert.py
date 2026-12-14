"""TCIA 같은 DICOM(.dcm) 영상을 PNG로 변환합니다. PNG에는 환자 태그가 들어가지 않습니다.

DICOM은 밝기 범위(12~16비트)가 넓어서 그대로 화면에 못 쓰므로,
윈도우(중심·폭)로 0~255 범위로 줄여 저장합니다. 이 변환은 정보 손실이 있는 처리입니다.
"""
from pathlib import Path


def _first(value):
    try:
        return float(value[0]) if hasattr(value, "__len__") and not isinstance(value, str) else float(value)
    except (TypeError, ValueError, IndexError):
        return None


def dicom_to_png_bytes(path, window_center=None, window_width=None):
    import io

    import numpy as np
    import pydicom
    from PIL import Image

    ds = pydicom.dcmread(str(path))
    array = ds.pixel_array.astype("float64")
    samples = int(getattr(ds, "SamplesPerPixel", 1))
    if samples == 1 and array.ndim == 3:  # 여러 프레임이면 가운데 프레임을 사용
        array = array[array.shape[0] // 2]
    array = array * float(getattr(ds, "RescaleSlope", 1)) + float(getattr(ds, "RescaleIntercept", 0))

    if samples == 3:
        low, high = array.min(), array.max()
    else:
        center = window_center if window_center is not None else _first(getattr(ds, "WindowCenter", None))
        width = window_width if window_width is not None else _first(getattr(ds, "WindowWidth", None))
        if center is not None and width and width > 0:
            low, high = center - width / 2, center + width / 2
        else:  # 윈도우 정보가 없으면 1~99 백분위수 사용
            low, high = np.percentile(array, [1, 99])
    if high <= low:
        high = low + 1
    scaled = (np.clip((array - low) / (high - low), 0, 1) * 255).astype("uint8")
    if samples == 1 and getattr(ds, "PhotometricInterpretation", "") == "MONOCHROME1":
        scaled = 255 - scaled

    buffer = io.BytesIO()
    Image.fromarray(scaled).save(buffer, format="PNG")
    return buffer.getvalue()


MODALITY_MAP = {"CR": "XR", "DX": "XR"}


def _read_header(path):
    import pydicom
    return pydicom.dcmread(str(path), stop_before_pixels=True)


def _sort_key(path):
    try:
        return (0, int(_read_header(path).InstanceNumber), path.name)
    except Exception:
        return (1, 0, path.name)


def _pick_evenly(items, count):
    """슬라이스가 많은 시리즈에서 처음부터 끝까지 고르게 count장을 고릅니다."""
    if not count or len(items) <= count:
        return list(items)
    if count == 1:
        return [items[len(items) // 2]]
    return [items[round(i * (len(items) - 1) / (count - 1))] for i in range(count)]


def _png_name(src, path):
    return "_".join(path.relative_to(src).with_suffix(".png").parts)


def _plan(src_dir, max_per_series):
    """폴더(시리즈)별로 변환할 파일을 고릅니다."""
    src = Path(src_dir)
    groups = {}
    for path in src.rglob("*"):
        if path.is_file() and path.suffix.lower() == ".dcm":
            groups.setdefault(path.parent, []).append(path)
    return [(folder, _pick_evenly(sorted(files, key=_sort_key), max_per_series))
            for folder, files in sorted(groups.items())]


def convert_folder(src_dir, dst_dir, window_center=None, window_width=None, max_per_series=None):
    """src_dir 아래 .dcm을 dst_dir에 PNG로 저장하고 파일별 결과를 돌려줍니다.

    max_per_series를 주면 폴더(시리즈)마다 그 수만큼만 고르게 골라 변환합니다.
    """
    src, dst = Path(src_dir), Path(dst_dir)
    dst.mkdir(parents=True, exist_ok=True)
    results = []
    for _, files in _plan(src, max_per_series):
        for path in files:
            name = _png_name(src, path)
            try:
                (dst / name).write_bytes(dicom_to_png_bytes(path, window_center, window_width))
                results.append((str(path), True, name))
            except Exception as error:
                hint = " (압축된 DICOM이면 'py -m pip install pylibjpeg pylibjpeg-libjpeg'가 필요할 수 있습니다)"
                results.append((str(path), False, f"{error}{hint}"))
    return results


def write_draft_csv(src_dir, dst_dir, csv_path, max_per_series=None, prefix="DEMO"):
    """변환된 시리즈마다 한 줄씩 cases.csv 초안을 만듭니다. 출처·라이선스는 직접 채워야 합니다."""
    import csv
    src, dst = Path(src_dir), Path(dst_dir)
    rows = []
    for folder, files in _plan(src, max_per_series):
        names = [_png_name(src, path) for path in files if (dst / _png_name(src, path)).is_file()]
        if not names:
            continue
        header = _read_header(files[0])
        modality = MODALITY_MAP.get(str(getattr(header, "Modality", "")), str(getattr(header, "Modality", "")))
        date = str(getattr(header, "StudyDate", ""))
        rows.append({
            "case_no": f"{prefix}-{len(rows) + 1:03d}",
            "exam_type": modality if modality in ("CT", "MR", "XR", "US", "MG", "NM", "PT") else "",
            "exam_date": f"{date[:4]}-{date[4:6]}-{date[6:8]}" if len(date) == 8 else "",
            "description": str(getattr(header, "SeriesDescription", "") or "").strip()[:100],
            "source": "TCIA", "source_url": "", "license": "",
            "image_files": ";".join(names),
        })
    columns = ["case_no", "exam_type", "exam_date", "description", "source", "source_url", "license", "image_files"]
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    return rows
