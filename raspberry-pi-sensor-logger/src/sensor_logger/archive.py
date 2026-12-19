"""通过既有回环预览端口只读提供采集端原始文件，禁止传入任意文件路径。"""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

_NAME = re.compile(
    r"(?:visible/(?:rgb[12]/)?color_\d{8}_\d{6}_\d{6}(?:_\d{2,})?\.jpg"
    r"|thermal/thermal_\d{8}_\d{6}_\d{6}_\d{6}\.png"
    r"|gas/gas_\d{4}-\d{2}-\d{2}\.csv)", re.ASCII
)


def _version(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_ino:x}-{stat.st_mtime_ns:x}-{stat.st_ctime_ns:x}-{stat.st_size:x}"


class Archive:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    def _file(self, name: str) -> Path:
        if not _NAME.fullmatch(name):
            raise ValueError("unsupported name")
        path = self.root / name
        if path.resolve() != path or not path.is_file():
            raise ValueError("not a capture file")
        return path

    def manifest(self) -> list[dict]:
        records = []
        for folder in ("visible", "visible/rgb1", "visible/rgb2", "gas", "thermal"):
            directory = self.root / folder
            if not directory.is_dir() or directory.resolve() != directory:
                continue
            for entry in directory.iterdir():
                name = f"{folder}/{entry.name}"
                if not _NAME.fullmatch(name) or entry.is_symlink():
                    continue
                try:
                    path = self._file(name)
                    version = _version(path)
                except (FileNotFoundError, ValueError):
                    continue  # 循环存档可能刚刚清理该文件。
                size = int(version.rsplit("-", 1)[-1], 16)
                if name.endswith(".csv"):
                    # 采集程序每次追加一条完整记录。末尾未换行的数据留到下一轮。
                    try:
                        with path.open("rb") as stream:
                            start = max(0, size - 65536)
                            stream.seek(start)
                            end = stream.read(size - start).rfind(b"\n")
                            if end < 0:
                                continue
                            size = start + end + 1
                    except FileNotFoundError:
                        continue
                if size:
                    records.append(dict(name=name, version=version, size=size))
        return records

    def serve(self, handler: BaseHTTPRequestHandler) -> None:
        """清单只传文件版本，按需计算校验值。版本变化时放弃本次读取。"""
        url = urlsplit(handler.path)
        if handler.headers.get("X-Inspection-Archive") != "1":
            handler.send_error(403)
            return
        if url.path == "/archive":
            try:
                data = json.dumps(self.manifest(), separators=(",", ":")).encode()
            except (OSError, ValueError):
                handler.send_error(409)
                return
            handler.send_response(200)
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Content-Length", str(len(data)))
            handler.end_headers()
            handler.wfile.write(data)
            return
        if url.path != "/archive/file":
            handler.send_error(404)
            return
        try:
            q = parse_qs(url.query, max_num_fields=5)
            path = self._file(q["name"][0])
            version = q["version"][0]
            size, offset = int(q["size"][0]), int(q["offset"][0])
            if not 0 <= offset <= size or version != _version(path):
                raise ValueError
            if size != path.stat().st_size and path.suffix != ".csv":
                raise ValueError
            stream = path.open("rb")
        except (KeyError, ValueError, OSError):
            handler.send_error(409)
            return
        with stream:
            digest = hashlib.sha256()
            remaining = size
            while remaining:
                block = stream.read(min(remaining, 128 * 1024))
                if not block:
                    handler.send_error(409)
                    return
                digest.update(block)
                remaining -= len(block)
            try:
                current_version = _version(path)
            except FileNotFoundError:
                handler.send_error(409)
                return
            if version != current_version:
                handler.send_error(409)
                return
            stream.seek(offset)
            handler.send_response(200)
            handler.send_header("Content-Type", "application/octet-stream")
            handler.send_header("X-Archive-SHA256", digest.hexdigest())
            handler.send_header("Content-Length", str(size - offset))
            handler.end_headers()
            try:
                remaining = size - offset
                while remaining:
                    block = stream.read(min(remaining, 128 * 1024))
                    if not block:
                        break
                    handler.wfile.write(block)
                    remaining -= len(block)
            except OSError:
                return
