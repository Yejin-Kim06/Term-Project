import pytest
from conftest import make_jpeg, make_png
from pacs_db import InvalidInput, LocalFileStore
from pacs_db.files import image_info


def test_png_and_jpeg_info():
    assert image_info(make_png(8, 6)) == {"format": "png", "width": 8, "height": 6}
    assert image_info(make_jpeg(20, 10)) == {"format": "jpeg", "width": 20, "height": 10}


@pytest.mark.parametrize("data", [b"", b"hello world", b"GIF89a....", b"\x89PNG\r\n\x1a\nshort"])
def test_invalid_files_rejected(data):
    with pytest.raises(InvalidInput):
        image_info(data)


def test_original_is_never_overwritten(tmp_path):
    files = LocalFileStore(tmp_path)
    files.save("C-1", "original", "a.png", make_png())
    with pytest.raises(InvalidInput):
        files.save("C-1", "original", "a.png", make_png())


def test_path_traversal_blocked(tmp_path):
    files = LocalFileStore(tmp_path)
    with pytest.raises(InvalidInput):
        files.read("../../etc/passwd")
    info = files.save("C-1", "original", "../../evil.png", make_png())
    assert ".." not in info["path"]


def test_too_large_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr("pacs_db.files.MAX_BYTES", 10)
    with pytest.raises(InvalidInput):
        LocalFileStore(tmp_path).save("C-1", "original", "a.png", make_png())
