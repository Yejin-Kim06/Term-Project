"""영상 파일 저장. DB(Firestore)에는 파일이 아니라 '파일 위치와 정보'만 저장합니다.

JCloud의 영구 저장 공간(root 경로)을 쓰며, Firebase Storage로 바꾸려면 이 클래스와
같은 save/read/delete 세 함수를 가진 클래스를 PacsDB에 넘기면 됩니다.
"""
import hashlib
import os
import re
import struct
from pathlib import Path

from .errors import InvalidInput, NotFound

MAX_BYTES = 20 * 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def image_info(data: bytes) -> dict:
    """PNG/JPEG만 허용하고 형식·가로·세로를 읽습니다. 그 밖의 파일은 InvalidInput."""
    if not data:
        raise InvalidInput("빈 파일입니다.")
    if data.startswith(PNG_SIGNATURE):
        if len(data) < 24 or data[12:16] != b"IHDR":
            raise InvalidInput("손상된 PNG 파일입니다.")
        width, height = struct.unpack(">II", data[16:24])
        return {"format": "png", "width": width, "height": height}
    if data.startswith(b"\xff\xd8\xff"):
        index = 2
        while index + 9 < len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            marker = data[index + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                index += 2
                continue
            length = struct.unpack(">H", data[index + 2:index + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                height, width = struct.unpack(">HH", data[index + 5:index + 9])
                return {"format": "jpeg", "width": width, "height": height}
            index += 2 + length
        raise InvalidInput("손상된 JPEG 파일입니다.")
    raise InvalidInput("지원하지 않는 파일 형식입니다. PNG 또는 JPEG만 등록할 수 있습니다.")


class LocalFileStore:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, case_id: str, kind: str, filename: str, data: bytes) -> dict:
        """kind는 'original' 또는 'result'. 같은 경로를 덮어쓰지 않습니다(원본 보존)."""
        if kind not in ("original", "result"):
            raise InvalidInput("파일 종류가 올바르지 않습니다.")
        if len(data) > MAX_BYTES:
            raise InvalidInput("파일이 너무 큽니다. 20MB 이하만 등록할 수 있습니다.")
        info = image_info(data)
        digest = hashlib.sha256(data).hexdigest()
        name = SAFE_NAME.sub("_", os.path.basename(filename or "image"))[:60] or "image"
        relative = f"{case_id}/{kind}/{digest[:12]}_{name}"
        target = self._resolve(relative)
        if target.exists():
            raise InvalidInput("같은 내용의 파일이 이미 있습니다.")
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(target.suffix + ".tmp")
        temp.write_bytes(data)
        os.replace(temp, target)  # 쓰는 도중 중단돼도 반쪽 파일이 남지 않게 합니다.
        return {"path": relative, "sha256": digest, "size": len(data), **info}

    def read(self, relative: str) -> bytes:
        target = self._resolve(relative)
        if not target.is_file():
            raise NotFound("저장된 파일을 찾을 수 없습니다.")
        return target.read_bytes()

    def delete(self, relative: str) -> None:
        try:
            self._resolve(relative).unlink()
        except FileNotFoundError:
            pass

    def _resolve(self, relative: str) -> Path:
        target = (self.root / relative).resolve()
        if self.root != target and self.root not in target.parents:
            raise InvalidInput("올바르지 않은 파일 경로입니다.")
        return target
