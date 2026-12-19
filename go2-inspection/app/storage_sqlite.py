"""短连接事务和可中断的 SQLite 锁冲突重试。"""
from __future__ import annotations

from contextlib import contextmanager
import logging
from pathlib import Path
import sqlite3
from threading import Event
import time
from typing import Callable, Iterator, TypeVar

DEFAULT_SQLITE_LOCK_RETRY_ATTEMPTS = 3
DEFAULT_SQLITE_LOCK_RETRY_DELAYS = (0.05, 0.15)
_RETRYABLE_SQLITE_LOCK_CODES = {
    getattr(sqlite3, "SQLITE_BUSY", 5),
    getattr(sqlite3, "SQLITE_LOCKED", 6),
}
_RETRYABLE_SQLITE_LOCK_MESSAGES = (
    "database is locked",
    "database table is locked",
    "database schema is locked",
    "database is busy",
)
_T = TypeVar("_T")
LOGGER = logging.getLogger(__name__)


def is_retryable_sqlite_lock_error(exc: BaseException) -> bool:
    """判断是否为明确的 SQLite 瞬时锁冲突，排除 I/O、损坏、磁盘满与约束错误。"""

    if not isinstance(exc, sqlite3.OperationalError):
        return False
    error_code = getattr(exc, "sqlite_errorcode", None)
    if isinstance(error_code, int):
        return (error_code & 0xFF) in _RETRYABLE_SQLITE_LOCK_CODES
    message = str(exc).lower()
    return any(token in message for token in _RETRYABLE_SQLITE_LOCK_MESSAGES)


def run_with_sqlite_lock_retry(
    operation: Callable[[], _T],
    *,
    max_attempts: int = DEFAULT_SQLITE_LOCK_RETRY_ATTEMPTS,
    retry_delays: Sequence[float] = DEFAULT_SQLITE_LOCK_RETRY_DELAYS,
    stop_event: Event | None = None,
    logger: logging.Logger | None = None,
    operation_name: str = "sqlite operation",
) -> _T:
    """对可安全重复的短 SQLite 操作执行有限锁冲突重试；等待期间不持有连接或写锁。"""

    attempts = max(1, int(max_attempts))
    log = logger or LOGGER
    for attempt in range(1, attempts + 1):
        try:
            return operation()
        except sqlite3.OperationalError as exc:
            if attempt >= attempts or not is_retryable_sqlite_lock_error(exc):
                raise
            delay_index = min(attempt - 1, len(retry_delays) - 1) if retry_delays else -1
            delay = float(retry_delays[delay_index]) if delay_index >= 0 else 0.0
            log.warning(
                "%s 遇到 SQLite 瞬时锁冲突（第 %d/%d 次），%.3fs 后重试：%s",
                operation_name,
                attempt,
                attempts,
                delay,
                exc,
            )
            if delay > 0:
                if stop_event is not None:
                    if stop_event.wait(delay):
                        raise
                else:
                    time.sleep(delay)
            elif stop_event is not None and stop_event.is_set():
                raise
    raise RuntimeError("unreachable retry state")


class SQLiteStore:
    database_path: Path

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """提供带外键约束的短连接，并统一管理提交、回滚和关闭。"""

        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
