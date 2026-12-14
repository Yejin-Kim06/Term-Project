import csv

import numpy as np
import pytest
from conftest import make_png
from pacs_db import LocalFileStore, MemoryStore, PacsDB
from pacs_db.dicom_convert import convert_folder, dicom_to_png_bytes, write_draft_csv
from pacs_db.files import image_info
from pacs_db.importer import format_report, import_cases


def write_csv(path, rows):
    columns = ["case_no", "exam_type", "exam_date", "description", "source", "source_url", "license", "image_files"]
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name, "") for name in columns})


@pytest.fixture
def importer_env(tmp_path):
    store = MemoryStore()
    db = PacsDB(store, LocalFileStore(tmp_path / "files"))
    store.set("users/reg", {"role": "registrar", "email": "r@test.com"})
    images = tmp_path / "png"
    images.mkdir()
    (images / "a.png").write_bytes(make_png(8, 6))
    (images / "b.png").write_bytes(make_png(9, 7))
    (images / "bad.png").write_bytes(b"not an image")
    return db, store, images, tmp_path / "cases.csv"


def test_import_creates_cases_and_images(importer_env):
    db, _, images, csv_path = importer_env
    write_csv(csv_path, [
        {"case_no": "T-1", "exam_type": "CT", "exam_date": "2026-12-01", "description": "흉부",
         "source": "TCIA", "source_url": "https://example.org/x", "license": "CC BY 4.0", "image_files": "a.png;b.png"},
    ])
    report = import_cases(db, "reg", csv_path, images)
    assert report[0]["case"] == "created" and report[0]["images_added"] == 2 and not report[0]["errors"]
    case = db.get_case("reg", "T-1")
    assert case["license"] == "CC BY 4.0" and case["is_mock"] is True
    assert len(db.list_images("reg", "T-1")) == 2


def test_import_is_repeatable_without_duplicates(importer_env):
    db, _, images, csv_path = importer_env
    write_csv(csv_path, [{"case_no": "T-1", "exam_type": "CT", "exam_date": "2026-12-01", "image_files": "a.png"}])
    import_cases(db, "reg", csv_path, images)
    again = import_cases(db, "reg", csv_path, images)
    assert again[0]["case"] == "existing" and again[0]["images_added"] == 0 and again[0]["images_skipped"] == 1
    assert len(db.list_images("reg", "T-1")) == 1


def test_bad_rows_do_not_stop_the_rest(importer_env):
    db, _, images, csv_path = importer_env
    write_csv(csv_path, [
        {"case_no": "bad id!", "exam_type": "CT", "exam_date": "2026-12-01"},
        {"case_no": "T-2", "exam_type": "CT", "exam_date": "2026-12-01", "image_files": "bad.png;missing.png;a.png"},
    ])
    report = import_cases(db, "reg", csv_path, images)
    assert report[0]["case"] == "failed"
    assert report[1]["case"] == "created" and report[1]["images_added"] == 1 and len(report[1]["errors"]) == 2
    assert "합계" in format_report(report)


def test_csv_missing_columns(importer_env):
    db, _, images, csv_path = importer_env
    csv_path.write_text("case_no,description\nT-1,x\n", encoding="utf-8")
    with pytest.raises(Exception, match="exam_type"):
        import_cases(db, "reg", csv_path, images)


def make_dicom(path, invert=False, window=True, modality="CT", number=1, series="흉부"):
    from pydicom.dataset import FileDataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, generate_uid
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.2"
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset(str(path), {}, file_meta=meta, preamble=b"\0" * 128)
    ds.PatientName = "TEST^PERSON"
    ds.Modality = modality
    ds.InstanceNumber = number
    ds.StudyDate = "20200315"
    ds.SeriesDescription = series
    ds.Rows, ds.Columns = 16, 16
    ds.BitsAllocated = ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 0
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME1" if invert else "MONOCHROME2"
    ds.RescaleSlope, ds.RescaleIntercept = 1, -1024
    if window:
        ds.WindowCenter, ds.WindowWidth = 40, 400
    ds.PixelData = (np.arange(256, dtype=np.uint16).reshape(16, 16) * 16).tobytes()
    ds.save_as(str(path))


def test_dicom_conversion(tmp_path):
    make_dicom(tmp_path / "a.dcm")
    png = dicom_to_png_bytes(tmp_path / "a.dcm")
    assert image_info(png) == {"format": "png", "width": 16, "height": 16}
    assert b"TEST" not in png  # 환자 이름 태그가 PNG에 들어가지 않음


def test_dicom_without_window_and_monochrome1(tmp_path):
    make_dicom(tmp_path / "a.dcm", window=False)
    make_dicom(tmp_path / "b.dcm", invert=True)
    assert image_info(dicom_to_png_bytes(tmp_path / "a.dcm"))["format"] == "png"
    assert image_info(dicom_to_png_bytes(tmp_path / "b.dcm"))["width"] == 16


def test_convert_folder_reports_failures(tmp_path):
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    make_dicom(src / "ok.dcm")
    (src / "sub" / "broken.dcm").write_bytes(b"garbage")
    results = convert_folder(src, tmp_path / "out")
    assert sorted(ok for _, ok, _ in results) == [False, True]
    assert (tmp_path / "out" / "ok.png").is_file()


def test_series_sampling_and_draft_csv(tmp_path):
    src = tmp_path / "src"
    (src / "serA").mkdir(parents=True)
    (src / "serB").mkdir()
    for number in range(1, 13):  # 12장짜리 시리즈, 파일 이름 순서와 InstanceNumber 순서를 다르게
        make_dicom(src / "serA" / f"z{13 - number:02d}.dcm", number=number)
    for number in range(1, 4):
        make_dicom(src / "serB" / f"{number}.dcm", modality="DX", number=number, series="Chest PA")
    results = convert_folder(src, tmp_path / "out", max_per_series=4)
    assert sum(ok for _, ok, _ in results) == 7  # 4 + 3
    rows = write_draft_csv(src, tmp_path / "out", tmp_path / "draft.csv", max_per_series=4)
    assert [r["case_no"] for r in rows] == ["DEMO-001", "DEMO-002"]
    assert rows[0]["exam_type"] == "CT" and rows[1]["exam_type"] == "XR"
    assert rows[0]["exam_date"] == "2020-03-15" and rows[1]["description"] == "Chest PA"
    assert len(rows[0]["image_files"].split(";")) == 4
    # 4장은 처음~끝에 고르게 퍼져 있어야 함(InstanceNumber 1, 5, 8, 12 -> 파일 z12,z08,z05,z01)
    assert rows[0]["image_files"].split(";") == [f"serA_z{n}.png" for n in ("12", "08", "05", "01")]


def test_draft_csv_can_be_imported(tmp_path):
    src = tmp_path / "src" / "ser"
    src.mkdir(parents=True)
    for number in range(1, 4):
        make_dicom(src / f"{number}.dcm", number=number)
    convert_folder(tmp_path / "src", tmp_path / "png", max_per_series=2)
    write_draft_csv(tmp_path / "src", tmp_path / "png", tmp_path / "draft.csv", max_per_series=2)
    store = MemoryStore()
    db = PacsDB(store, LocalFileStore(tmp_path / "files"))
    store.set("users/reg", {"role": "registrar", "email": "r@test.com"})
    report = import_cases(db, "reg", tmp_path / "draft.csv", tmp_path / "png")
    assert report[0]["case"] == "created" and report[0]["images_added"] == 2 and not report[0]["errors"]


def test_draft_from_image_folder_then_import(tmp_path):
    from pacs_db.draft import write_draft_from_images
    root = tmp_path / "kaggle"
    for label in ("NORMAL", "PNEUMONIA"):
        (root / "train" / label).mkdir(parents=True)
        for index in range(10):
            (root / "train" / label / f"img{index:02d}.png").write_bytes(make_png(8 + index, 6))
    (root / "readme.txt").write_text("not an image")
    rows = write_draft_from_images(root, tmp_path / "draft.csv", exam_type="XR", exam_date="2026-12-01",
                                   per_case=2, limit=8, source="Kaggle", source_url="https://example.org",
                                   license="CC0")
    assert len(rows) == 4 and all(len(r["image_files"].split(";")) == 2 for r in rows)
    used = {name.split("/")[-2] for r in rows for name in r["image_files"].split(";")}
    assert used == {"NORMAL", "PNEUMONIA"}  # 두 폴더에서 고르게 선택
    store = MemoryStore()
    db = PacsDB(store, LocalFileStore(tmp_path / "files"))
    store.set("users/reg", {"role": "registrar", "email": "r@test.com"})
    report = import_cases(db, "reg", tmp_path / "draft.csv", root)
    assert all(item["case"] == "created" and not item["errors"] for item in report)
    assert sum(item["images_added"] for item in report) == 8
    assert db.get_case("reg", "DEMO-001")["license"] == "CC0"
