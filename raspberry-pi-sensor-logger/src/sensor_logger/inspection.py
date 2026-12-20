"""协调预览、巡检存档和自动联动。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import threading


class Inspection:
    def __init__(self, recording: bool = False, on_stop: Callable[[], None] | None = None):
        self._commands = threading.Lock()
        self._idle = threading.Condition()
        self._writers = 0
        self._session = object() if recording else None
        self._on_stop = on_stop

    @property
    def session(self) -> object | None:
        with self._idle:
            return self._session

    def set_recording(self, enabled: bool) -> bool:
        with self._commands:
            with self._idle:
                if enabled == (self._session is not None):
                    return enabled
                self._session = object() if enabled else None
                if not enabled:
                    self._idle.wait_for(lambda: self._writers == 0)
            if not enabled and self._on_stop:
                self._on_stop()
            return enabled

    @contextmanager
    def commit(self, session: object | None) -> Iterator[bool]:
        # 各路独立写入。停止先拒绝新写入，再等待已有写入结束。
        # 读硬件和编码不占锁，跨轮返回的旧帧只供预览。
        with self._idle:
            active = session is not None and session is self._session
            if active:
                self._writers += 1
        try:
            yield active
        finally:
            if active:
                with self._idle:
                    self._writers -= 1
                    if not self._writers:
                        self._idle.notify_all()
