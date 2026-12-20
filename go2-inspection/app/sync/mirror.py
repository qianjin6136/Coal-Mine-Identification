"""单写入者的本地镜像。只在长度、摘要和文件格式通过后发布。"""
from __future__ import annotations

from contextlib import closing, contextmanager
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
from threading import Event
import time

from PIL import Image

from .transport import Config, Entry, Transport


def below(root: Path, name: str) -> Path:
    path = root / name
    if path.resolve() != path or not path.is_relative_to(root):
        raise ValueError("同步目录含链接或非法路径")
    return path


def checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _validate(path: Path, name: str) -> None:
    if name.endswith(".csv"):
        with path.open("rb") as stream:
            stream.seek(-1, 2)
            if stream.read(1) != b"\n":
                raise ValueError("CSV 末行尚未完成")
        return
    expected = "JPEG" if name.endswith(".jpg") else "PNG"
    with Image.open(path) as image:
        if image.format != expected:
            raise ValueError("图片类型不匹配")
        image.verify()
    if expected == "JPEG":
        with path.open("rb") as stream:
            stream.seek(-2, 2)
            if stream.read() != b"\xff\xd9":
                raise ValueError("JPEG 尚未完成")


class Mirror:
    def __init__(self, config: Config, stop: Event):
        self.config = config
        self.transport = Transport(config)
        self.stop = stop
        self.transferred = 0
        self.completed = 0
        self.resumed = 0

    @contextmanager
    def connect(self):
        root = self.config.root
        state = below(root, "state")
        state.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(below(root, "state/files.sqlite"), timeout=2)) as db:
            db.row_factory = sqlite3.Row
            db.execute("""CREATE TABLE IF NOT EXISTS files(
                name TEXT PRIMARY KEY, version TEXT, size INTEGER, digest TEXT, mtime INTEGER)""")
            yield db

    def check_space(self, size: int):
        if shutil.disk_usage(self.config.root).free < size + self.config.reserve_mb * 1024**2:
            raise OSError("同步目录剩余空间不足，已暂停写入")

    def path(self, entry: Entry):
        return below(self.config.root, "incoming/" + entry.name)

    def fetch(self, db: sqlite3.Connection, entry: Entry) -> str:
        final = self.path(entry)
        row = db.execute("SELECT * FROM files WHERE name=?", (entry.name,)).fetchone()
        stat = final.stat() if final.exists() else None
        known = row and stat and stat.st_size == row["size"] and stat.st_mtime_ns == row["mtime"]
        if known and row["version"] == entry.version and row["size"] == entry.size:
            return row["digest"]

        final.parent.mkdir(parents=True, exist_ok=True)
        part = below(self.config.root, "partial/" + entry.name + ".part")
        part.parent.mkdir(parents=True, exist_ok=True)
        stamp = part.with_suffix(".version")
        below(self.config.root, str(stamp.relative_to(self.config.root)))
        if not stamp.exists() or stamp.read_text("ascii") != entry.version:
            part.unlink(missing_ok=True)
            stamp.write_text(entry.version, encoding="ascii")
        if part.exists() and part.stat().st_size > entry.size:
            part.unlink()
        self.check_space(entry.size - (part.stat().st_size if part.exists() else 0))

        if stat and entry.name.endswith(".csv") and stat.st_size < entry.size and not part.exists():
            # 仅从已校验的旧版本继承前缀。校验失败时下一轮完整下载并检查冲突。
            if known:
                shutil.copyfile(final, part)
            elif row and row["digest"] != checksum(final):
                raise ValueError(f"本地 CSV 已被修改 {entry.name}")
        offset = part.stat().st_size if part.exists() else 0
        # 原件已存在但状态库丢失时，先只取校验头核对，避免重传整个文件。
        if stat and stat.st_size == entry.size:
            offset = entry.size
        with self.transport.open(entry, offset) as (response, digest):
            if stat and stat.st_size == entry.size and checksum(final) == digest:
                part.unlink(missing_ok=True)
            else:
                if stat and (not entry.name.endswith(".csv") or stat.st_size >= entry.size):
                    raise ValueError(f"同名原件冲突，已保留本地文件 {entry.name}")
                if offset:
                    self.resumed += 1
                self._write(response, part, entry.size - offset)
                if checksum(part) != digest:
                    part.unlink()
                    if stat and entry.name.endswith(".csv"):
                        raise ValueError(f"CSV 前缀变化或内容损坏，保留原件 {entry.name}")
                    raise ValueError(f"校验失败 {entry.name}")
                try:
                    _validate(part, entry.name)
                except (OSError, ValueError, SyntaxError):
                    part.unlink(missing_ok=True)
                    raise
                # 限速下载可能跨过停止时刻。保留暂存文件，下一轮再校验发布。
                self.transport.require_recording()
                if stat:
                    with final.open("rb") as old, part.open("rb") as new:
                        while chunk := old.read(self.config.block):
                            if chunk != new.read(len(chunk)):
                                raise ValueError(f"CSV 前缀冲突 {entry.name}")
                    now = final.stat()
                    if (now.st_size, now.st_mtime_ns) != (stat.st_size, stat.st_mtime_ns):
                        raise ValueError(f"同步期间本地日志被修改 {entry.name}")
                    os.replace(part, final)
                else:
                    if final.exists():
                        raise ValueError(f"同步期间出现同名文件 {entry.name}")
                    part.rename(final)
                self.completed += 1
        stamp.unlink(missing_ok=True)
        with db:
            db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?)",
                       (entry.name, entry.version, entry.size, digest, final.stat().st_mtime_ns))
        return digest

    def _write(self, response, path: Path, remaining: int):
        rate = self.config.bytes_per_second
        block = min(self.config.block, rate) if rate else self.config.block
        started = time.monotonic()
        received = 0
        next_check = started + 1
        with path.open("ab") as stream:
            while remaining > 0:
                if self.stop.is_set():
                    raise InterruptedError("同步正在停止")
                if time.monotonic() >= next_check:
                    self.transport.require_recording()
                    next_check = time.monotonic() + 1
                data = response.read(min(block, remaining))
                if not data:
                    raise OSError("文件传输中断")
                stream.write(data)
                remaining -= len(data)
                received += len(data)
                self.transferred += len(data)
                if rate and self.stop.wait(max(0, received / rate - (time.monotonic() - started))):
                    raise InterruptedError("同步正在停止")
            stream.flush()
            os.fsync(stream.fileno())
