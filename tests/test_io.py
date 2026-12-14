import cv2
import numpy as np
import pytest

from imageproc.io import ImageLoadError, load_image, window_to_uint8


def _png(arr=None, ext=".png"):
    arr = np.tile(np.arange(64, dtype=np.uint8), (64, 1)) if arr is None else arr
    return cv2.imencode(ext, arr)[1].tobytes()


def test_load_png_and_jpeg():
    for name, ext in (("a.png", ".png"), ("a.jpg", ".jpg"), ("a.JPEG", ".jpg")):
        li = load_image(_png(ext=ext), name)
        assert li.pixels.shape[:2] == (64, 64) and li.sha256 and li.source_format in ("png", "jpeg")


def test_original_is_readonly():
    li = load_image(_png(), "a.png")
    with pytest.raises(ValueError):
        li.pixels[0, 0] = 1


@pytest.mark.parametrize("data,name,msg", [
    (b"", "a.png", "빈 파일"),
    (b"hello", "a.png", "손상"),
    (b"hello", "a.gif", "지원하지 않는"),
    (b"hello", "noext", "지원하지 않는"),
    (b"not dicom", "a.dcm", "DICOM"),
])
def test_invalid_files_give_reason(data, name, msg):
    with pytest.raises(ImageLoadError, match=msg):
        load_image(data, name)


def test_16bit_png_is_windowed_to_uint8():
    a16 = (np.tile(np.arange(64), (64, 1)) * 500).astype(np.uint16)
    li = load_image(cv2.imencode(".png", a16)[1].tobytes(), "x.png")
    assert li.pixels.dtype == np.uint8


def test_window_fixed():
    out = window_to_uint8(np.array([[-1000, 0, 40, 400, 3000]]), center=40, width=400)
    assert out[0, 0] == 0 and out[0, -1] == 255 and 100 < out[0, 2] < 160


def _make_dicom(photometric="MONOCHROME2", frames=1):
    import pydicom
    from pydicom.dataset import FileDataset, FileMetaDataset
    from pydicom.uid import ExplicitVRLittleEndian, generate_uid
    meta = FileMetaDataset()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.7"
    meta.MediaStorageSOPInstanceUID = generate_uid()
    ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
    ds.PatientName = "TEST^SECRET"
    ds.Modality = "OT"
    ds.Rows = ds.Columns = 32
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = photometric
    ds.BitsAllocated = 16
    ds.BitsStored = 12
    ds.HighBit = 11
    ds.PixelRepresentation = 0
    ds.RescaleIntercept = -1000
    ds.RescaleSlope = 1
    ds.WindowCenter, ds.WindowWidth = 0, 2000
    base = (np.tile(np.arange(32), (32, 1)) * 100).astype(np.uint16)
    if frames > 1:
        ds.NumberOfFrames = frames
        base = np.stack([base + i * 10 for i in range(frames)])
    ds.PixelData = base.tobytes()
    import io
    b = io.BytesIO()
    pydicom.dcmwrite(b, ds)
    return b.getvalue()


def test_dicom_loads_and_hides_phi():
    li = load_image(_make_dicom(), "s.dcm")
    assert li.source_format == "dicom" and li.pixels.shape == (32, 32)
    assert "PatientName" not in li.meta and "SECRET" not in str(li.meta)
    assert li.pixels[0, 0] < li.pixels[0, -1]


def test_dicom_monochrome1_inverted():
    a = load_image(_make_dicom("MONOCHROME2"), "s.dcm").pixels
    b = load_image(_make_dicom("MONOCHROME1"), "s.dcm").pixels
    assert np.array_equal(a, 255 - b)


def test_dicom_multiframe_and_bad_frame():
    d = _make_dicom(frames=3)
    assert load_image(d, "s.dcm", frame=2).pixels.shape == (32, 32)
    with pytest.raises(ImageLoadError, match="프레임"):
        load_image(d, "s.dcm", frame=5)
