import struct
import sys
import zlib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pacs_db import LocalFileStore, MemoryStore, PacsDB  # noqa: E402


def make_png(width=8, height=6):
    def chunk(kind, body):
        crc = zlib.crc32(kind + body) & 0xFFFFFFFF
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc)
    raw = b"".join(b"\x00" + b"\x80" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def make_jpeg(width=20, height=10):
    return (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
            + b"\xff\xc0\x00\x11\x08" + struct.pack(">HH", height, width)
            + b"\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01" + b"\xff\xd9")


class FailingStore(MemoryStore):
    """images/runs 기록 저장만 실패시키는 저장소(저장 실패 상황 재현용)."""
    fail_on = ()

    def add(self, collection, data):
        if any(collection.endswith(name) for name in self.fail_on):
            raise RuntimeError("저장 실패")
        return super().add(collection, data)

    def create(self, path, data):
        if any(name in path for name in self.fail_on):
            raise RuntimeError("저장 실패")
        return super().create(path, data)


@pytest.fixture
def env(tmp_path):
    store = FailingStore()
    db = PacsDB(store, LocalFileStore(tmp_path / "files"))
    for uid, role in [("reg1", "registrar"), ("reg2", "registrar"), ("rev1", "reviewer"),
                      ("rev2", "reviewer"), ("adm", "admin")]:
        store.set(f"users/{uid}", {"role": role, "email": f"{uid}@test.com", "name": uid})
    return db, store


@pytest.fixture
def case_in_review(env):
    """reg1이 등록 -> adm이 rev1에 배정 -> rev1이 검토 시작한 케이스."""
    db, store = env
    db.create_case("reg1", "C-001", "CT", "2026-12-01", "흉부")
    image = db.add_image("reg1", "C-001", "a.png", make_png())
    db.assign_case("adm", "C-001", "rev1")
    db.change_status("rev1", "C-001", "in_review")
    return db, store, image["id"]
