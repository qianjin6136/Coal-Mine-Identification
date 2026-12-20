"""监控面板活动触发的单消费者同步，不调用模型或硬件控制接口。"""
from __future__ import annotations

from collections import defaultdict
import logging
from threading import Event, Lock, Thread
import time

from .batches import Snapshots
from .mirror import Mirror
from .transport import Config, Entry, InspectionPaused

LOGGER = logging.getLogger(__name__)


class SyncManager:
    def __init__(self, config: Config):
        self.config = config
        self.stopping = Event()
        self.wake = Event()
        self.guard = Lock()
        self.cycle = Lock()
        self.worker: Thread | None = None
        self.deadline = 0.0
        self.mirror = Mirror(config, self.stopping)
        self.snapshots = Snapshots(self.mirror)
        self.recording = False
        self.last_success = None
        self.error = None

    def touch(self):
        with self.guard:
            if self.stopping.is_set():
                return
            now = time.monotonic()
            idle = now >= self.deadline
            self.deadline = now + self.config.activity
            if not self.worker or not self.worker.is_alive():
                self.worker = Thread(target=self._loop, name="inspection-sync", daemon=True)
                self.worker.start()
            if idle:
                self.wake.set()

    def stop(self):
        with self.guard:
            self.stopping.set()
            self.wake.set()
            thread = self.worker
        if thread:
            thread.join(timeout=self.config.connect_timeout + self.config.timeout + 2)

    def status(self):
        return {
            "enabled": True, "active": self.recording and self.deadline > time.monotonic() and not self.stopping.is_set(),
            "last_success": self.last_success, "error": self.error,
            "files": self.mirror.completed, "bytes": self.mirror.transferred,
            "resumed": self.mirror.resumed,
        }

    def sync_once(self, *, require_activity=False):
        if not self.cycle.acquire(blocking=False):
            return
        try:
            entries = self.mirror.transport.manifest()
            self.recording = True
            self.snapshots.load()
            groups: dict[str, list[Entry]] = defaultdict(list)
            for entry in sorted(entries, key=lambda e: e.name):
                groups[entry.day].append(entry)
            first_error = None
            with self.mirror.connect() as db:
                for day in sorted(groups, reverse=True):
                    verified = []
                    for entry in groups[day]:
                        if self.stopping.is_set() or (
                            require_activity and time.monotonic() >= self.deadline
                        ):
                            return
                        try:
                            verified.append((entry, self.mirror.fetch(db, entry)))
                        except (ConnectionError, TimeoutError, InterruptedError):
                            raise
                        except (OSError, ValueError, SyntaxError) as exc:
                            first_error = first_error or exc
                    if len(verified) == len(groups[day]):
                        self.mirror.transport.require_recording()
                        self.snapshots.publish(day, verified)
            if first_error:
                raise first_error
            self.last_success = time.time()
        except InspectionPaused:
            self.recording = False
        finally:
            self.cycle.release()

    def _loop(self):
        delay = self.config.interval
        while not self.stopping.is_set():
            if time.monotonic() >= self.deadline:
                self.wake.wait()
            self.wake.clear()
            if self.stopping.is_set():
                return
            try:
                self.sync_once(require_activity=True)
            except Exception as exc:
                self.recording = False
                message = str(exc)[:300]
                if message != self.error and not self.stopping.is_set():
                    LOGGER.warning("原件同步暂停，稍后重试：%s", message)
                self.error = message
                delay = min(self.config.max_backoff, delay * 2)
            else:
                delay = self.config.interval
                self.error = None
            self.wake.wait(delay)
