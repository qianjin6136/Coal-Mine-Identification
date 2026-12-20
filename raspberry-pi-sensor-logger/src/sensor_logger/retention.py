"""限制采集目录大小，按文件的最后写入时间淘汰最旧的存档。"""

import logging
import os
from pathlib import Path
import stat
from threading import Lock


class DataRetention:
    def __init__(self, root: Path, max_bytes: int) -> None:
        self.root = root
        self.max_bytes = max_bytes
        # CSV 是追加写入，清理时不能删除正在写的文件。
        self.lock = Lock()
        self.logger = logging.getLogger("sensor_logger")

    def prune(self, *, include_temporary: bool = False) -> None:
        with self.lock:
            files = []
            total = 0
            for directory, _, names in os.walk(self.root, followlinks=False):
                for name in names:
                    path = Path(directory) / name
                    try:
                        info = path.lstat()
                    except FileNotFoundError:
                        continue
                    except OSError as exc:
                        self.logger.warning("无法检查存档 %s：%s", path, exc)
                        continue
                    if not stat.S_ISREG(info.st_mode):
                        continue
                    total += info.st_size
                    if include_temporary or path.suffix != ".tmp":
                        files.append((info.st_mtime_ns, path, info.st_size))

            removed = 0
            for _, path, size in sorted(files):
                if total <= self.max_bytes:
                    break
                try:
                    path.unlink(missing_ok=True)
                except OSError as exc:
                    self.logger.warning("无法清理存档 %s：%s", path, exc)
                    continue
                total -= size
                removed += 1
            if removed:
                self.logger.info("存档空间限制：已清理 %d 个最旧文件，剩余约 %.1f MiB", removed, total / 1024**2)
            if total > self.max_bytes:
                self.logger.warning("数据目录仍超过大小限制：%.1f MiB", total / 1024**2)

    def run(self, stop_event, inspection) -> None:
        while not stop_event.wait(1):
            with inspection.commit(inspection.session) as recording:
                if recording:
                    self.prune()
