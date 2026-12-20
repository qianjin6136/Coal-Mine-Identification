"""通过既有原件传输协议持续接收两路 RGB 训练照片。"""

from datetime import datetime
import logging
import os
from pathlib import Path
from threading import Event, Lock, Thread

from .sync.mirror import Mirror, below
from .sync.transport import Config, Entry, InspectionPaused


class TrainingMirror(Mirror):
    def path(self, entry: Entry) -> Path:
        return below(self.config.root, entry.name.removeprefix("visible/"))


class RgbArchiveSync:
    def __init__(self, project_root: Path, archive_root: Path | None = None) -> None:
        port = os.environ.get("GO2_LIVE_PORT", "")
        self.port = int(port) if port.isdecimal() and 1 <= int(port) <= 65535 else None
        directory = Path(os.environ.get("GO2_RGB_SYNC_DIR") or "training_input/captured").expanduser()
        self.directory = (project_root / directory).resolve()
        self._stop = Event()
        self._lock = Lock()
        self._thread: Thread | None = None
        self._status = {"recording": False, "last_sync_at": None, "last_error": None}
        self.logger = logging.getLogger(__name__)
        if archive_root is not None and (self.directory.is_relative_to(archive_root)
                                         or archive_root.is_relative_to(self.directory)):
            self.port = None
            self._status["last_error"] = "训练采集目录与全量巡检原件同步目录重叠，请修改 GO2_RGB_SYNC_DIR"
        self.mirror = None
        if self.port is not None:
            config = Config(root=self.directory, port=self.port, reserve_mb=0)
            self.mirror = TrainingMirror(config, self._stop)

    def start(self) -> None:
        if self.mirror is None or (self._thread and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = Thread(target=self._run, name="rgb-archive-sync", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=13)

    def status(self) -> dict:
        with self._lock:
            return {
                "enabled": self.mirror is not None,
                "running": bool(self._thread and self._thread.is_alive() and self._status["recording"]),
                "directory": str(self.directory),
                "copied": self.mirror.completed if self.mirror else 0,
                **self._status,
            }

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                recording = self.sync_once()
                with self._lock:
                    self._status.update(recording=recording, last_error=None)
                    if recording:
                        self._status["last_sync_at"] = datetime.now().astimezone().isoformat()
            except Exception as exc:
                message = str(exc)
                with self._lock:
                    if self._status["last_error"] != message:
                        self.logger.warning("RGB 原图同步暂不可用：%s", message)
                    self._status.update(recording=False, last_error=message)
            self._stop.wait(1)

    def sync_once(self) -> bool:
        """仅同步双路相机已经完成存档的图片；旧图优先补齐。"""
        if self.mirror is None:
            return False
        try:
            self._copy()
        except InspectionPaused:
            return False
        return True

    def _copy(self) -> None:
        entries = self.mirror.transport.manifest()
        error = None
        with self.mirror.connect() as db:
            for entry in sorted(entries, key=lambda item: (Path(item.name).name, item.name)):
                if self._stop.is_set():
                    return
                if not entry.name.startswith(("visible/rgb1/", "visible/rgb2/")):
                    continue
                try:
                    self.mirror.fetch(db, entry)
                except (ConnectionError, TimeoutError, InterruptedError):
                    raise
                except (OSError, ValueError, SyntaxError) as exc:
                    error = error or exc
        if error:
            raise error
