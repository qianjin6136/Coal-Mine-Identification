"""离线批次的状态转换、完整性校验和恢复事务。"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Sequence

from .errors import BatchStateConflictError, CaptureNotFoundError, ValidationError
from .storage_sqlite import SQLiteStore

_TERMINAL_BATCH_STATUSES = {"completed", "completed_with_errors", "failed"}
_ACTIVE_BATCH_STATUSES = {"queued", "running", "collecting"}
_COUNTED_ITEM_STATUSES = {"succeeded", "failed"}


class OfflineStore(SQLiteStore):
    def offline_batch_exists(self, batch_id: str) -> bool:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT 1 FROM offline_batches WHERE batch_id = ?", (batch_id,)
            ).fetchone()
        return row is not None

    def create_offline_batch(
        self,
        batch_id: str,
        source_path: Path,
        items: Sequence[dict[str, Any]],
        *,
        gas_row_count: int,
        thermal_frame_count: int,
        diagnostics: Sequence[dict[str, Any]] = (),
    ) -> dict[str, Any]:
        """原子登记一个经过预检的离线批次及其抓拍处理清单。"""

        now = datetime.now(timezone.utc).isoformat()
        failed_count = sum(1 for item in items if item.get("error"))
        with self._connection() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO offline_batches (
                        batch_id, source_path, discovered_at, queued_at, status,
                        capture_total, capture_failed, gas_row_count,
                        thermal_frame_count, warning_count, diagnostics_json
                    ) VALUES (?, ?, ?, ?, 'awaiting_detection_confirmation', ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        batch_id,
                        str(Path(source_path).resolve()),
                        now,
                        now,
                        len(items),
                        failed_count,
                        gas_row_count,
                        thermal_frame_count,
                        len(diagnostics),
                        json.dumps(list(diagnostics), ensure_ascii=False),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValidationError(f"offline batch already exists: {batch_id}") from exc
            connection.executemany(
                """
                INSERT INTO batch_capture_items (
                    batch_id, relative_path, capture_id, status, error
                ) VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (
                        batch_id,
                        str(item["relative_path"]),
                        item.get("capture_id"),
                        "failed" if item.get("error") else "pending",
                        item.get("error"),
                    )
                    for item in items
                ],
            )
            return self._get_offline_batch(connection, batch_id)

    def list_offline_batches(self) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT o.*,
                    (
                        SELECT i.error FROM batch_capture_items i
                        WHERE i.batch_id = o.batch_id
                          AND i.status = 'failed' AND i.error IS NOT NULL
                        ORDER BY i.relative_path LIMIT 1
                    ) AS first_item_error,
                    COALESCE(stats.item_total, 0) AS _actual_item_total,
                    COALESCE(stats.item_succeeded, 0) AS _actual_item_succeeded,
                    COALESCE(stats.item_failed, 0) AS _actual_item_failed,
                    COALESCE(stats.item_unfinished, 0) AS _actual_item_unfinished
                FROM offline_batches o
                LEFT JOIN (
                    SELECT
                        batch_id,
                        COUNT(*) AS item_total,
                        SUM(CASE WHEN status = 'succeeded' THEN 1 ELSE 0 END) AS item_succeeded,
                        SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS item_failed,
                        SUM(CASE WHEN status NOT IN ('succeeded', 'failed') THEN 1 ELSE 0 END) AS item_unfinished
                    FROM batch_capture_items
                    GROUP BY batch_id
                ) stats ON stats.batch_id = o.batch_id
                ORDER BY o.discovered_at DESC
                """
            ).fetchall()
        return [
            self._offline_batch_dict(
                row,
                item_stats={
                    "item_total": int(row["_actual_item_total"] or 0),
                    "item_succeeded": int(row["_actual_item_succeeded"] or 0),
                    "item_failed": int(row["_actual_item_failed"] or 0),
                    "item_unfinished": int(row["_actual_item_unfinished"] or 0),
                },
            )
            for row in rows
        ]

    def get_offline_batch(
        self, batch_id: str, *, include_items: bool = True
    ) -> dict[str, Any]:
        with self._connection() as connection:
            return self._get_offline_batch(
                connection, batch_id, include_items=include_items
            )

    @staticmethod
    def _batch_item_stats(
        connection: sqlite3.Connection, batch_id: str
    ) -> dict[str, int]:
        """在既有连接内汇总实际图片处理状态，用于报告完整性校验。"""

        row = connection.execute(
            """
            SELECT
                COUNT(*) AS item_total,
                SUM(CASE WHEN status = 'succeeded' THEN 1 ELSE 0 END) AS item_succeeded,
                SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS item_failed,
                SUM(CASE WHEN status NOT IN ('succeeded', 'failed') THEN 1 ELSE 0 END) AS item_unfinished
            FROM batch_capture_items
            WHERE batch_id = ?
            """,
            (batch_id,),
        ).fetchone()
        return {
            "item_total": int(row["item_total"] or 0),
            "item_succeeded": int(row["item_succeeded"] or 0),
            "item_failed": int(row["item_failed"] or 0),
            "item_unfinished": int(row["item_unfinished"] or 0),
        }

    @staticmethod
    def _item_stats_from_rows(items: Sequence[sqlite3.Row]) -> dict[str, int]:
        item_total = len(items)
        item_succeeded = sum(1 for item in items if str(item["status"]) == "succeeded")
        item_failed = sum(1 for item in items if str(item["status"]) == "failed")
        item_unfinished = item_total - item_succeeded - item_failed
        return {
            "item_total": item_total,
            "item_succeeded": item_succeeded,
            "item_failed": item_failed,
            "item_unfinished": item_unfinished,
        }

    @staticmethod
    def _sensors_unfinished(batch: dict[str, Any]) -> bool:
        return batch["sensor_status"] == "running" or (
            batch["sensor_status"] == "pending"
            and bool(batch["gas_row_count"] or batch["thermal_frame_count"])
        )

    @classmethod
    def _is_batch_processing_complete(
        cls,
        batch_data: dict[str, Any], item_stats: dict[str, int] | None
    ) -> bool:
        """统一判定批次是否不存在 pending/running 未完成图片且汇总统计一致。"""

        if cls._sensors_unfinished(batch_data):
            return False
        total = int(batch_data.get("capture_total") or 0)
        succeeded = int(batch_data.get("capture_succeeded") or 0)
        failed = int(batch_data.get("capture_failed") or 0)
        if item_stats is None:
            return (succeeded + failed) == total
        return (
            int(item_stats.get("item_unfinished") or 0) == 0
            and int(item_stats.get("item_total") or 0) == total
            and int(item_stats.get("item_succeeded") or 0) == succeeded
            and int(item_stats.get("item_failed") or 0) == failed
            and (succeeded + failed) == total
        )

    @classmethod
    def _get_offline_batch(
        cls,
        connection: sqlite3.Connection,
        batch_id: str,
        *,
        include_items: bool = True,
    ) -> dict[str, Any]:
        """在既有连接内读取批次及其抓拍清单，避免嵌套创建独立数据库连接。"""

        row = connection.execute(
            "SELECT * FROM offline_batches WHERE batch_id = ?", (batch_id,)
        ).fetchone()
        if row is None:
            raise CaptureNotFoundError(batch_id)
        if include_items:
            items = connection.execute(
                """
                SELECT relative_path, capture_id, status, error
                FROM batch_capture_items
                WHERE batch_id = ?
                ORDER BY relative_path
                """,
                (batch_id,),
            ).fetchall()
            item_stats = cls._item_stats_from_rows(items)
        else:
            items = []
            item_stats = cls._batch_item_stats(connection, batch_id)
        result = cls._offline_batch_dict(row, item_stats=item_stats)
        if include_items:
            result["items"] = [dict(item) for item in items]
        return result

    @classmethod
    def _offline_batch_dict(
        cls,
        row: sqlite3.Row,
        *,
        item_stats: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        result = dict(row)
        for internal_key in (
            "_actual_item_total",
            "_actual_item_succeeded",
            "_actual_item_failed",
            "_actual_item_unfinished",
        ):
            result.pop(internal_key, None)
        try:
            result["diagnostics"] = json.loads(result.pop("diagnostics_json"))
        except (json.JSONDecodeError, TypeError):
            result["diagnostics"] = []
            result.pop("diagnostics_json", None)
        try:
            result["manual_readings"] = json.loads(
                result.pop("manual_readings_json") or "{}"
            )
        except (json.JSONDecodeError, TypeError):
            result["manual_readings"] = {}
            result.pop("manual_readings_json", None)
        total = int(result.get("capture_total") or 0)
        succeeded = int(result.get("capture_succeeded") or 0)
        failed = int(result.get("capture_failed") or 0)
        unfinished = (
            int(item_stats["item_unfinished"])
            if item_stats is not None
            else max(0, total - succeeded - failed)
        )
        result["capture_pending"] = max(unfinished, max(0, total - succeeded - failed))
        result["progress_percent"] = (
            round((succeeded + failed) * 100 / total, 1) if total else 0.0
        )
        terminal = result.get("status") in _TERMINAL_BATCH_STATUSES
        complete = cls._is_batch_processing_complete(result, item_stats)
        if terminal and not complete:
            # 旧版异常终态沿用面板的失败项重试入口，不改原始计数。
            result["status"] = "failed"
        result["can_start_detection"] = (
            result.get("status") == "awaiting_detection_confirmation"
            and result["sensor_status"] != "running"
        )
        result["can_confirm_report"] = (
            terminal and complete and not result.get("report_confirmed_at")
        )
        result["report_available"] = (
            terminal and complete and bool(result.get("report_confirmed_at"))
        )
        return result

    def save_offline_batch_manual_readings(
        self,
        batch_id: str,
        readings: dict[str, Any],
    ) -> dict[str, Any]:
        """保存批次人工仪表读数，并撤销已有报告确认。"""

        with self._connection() as connection:
            row = connection.execute(
                "SELECT 1 FROM offline_batches WHERE batch_id = ?", (batch_id,)
            ).fetchone()
            if row is None:
                raise CaptureNotFoundError(batch_id)
            for section in ("substation", "pump_room"):
                evidence = (readings.get(section) or {}).get("evidence_capture_id")
                if not evidence:
                    continue
                belongs = connection.execute(
                    """
                    SELECT 1 FROM batch_capture_items
                    WHERE batch_id = ? AND capture_id = ? AND status = 'succeeded'
                    """,
                    (batch_id, evidence),
                ).fetchone()
                if belongs is None:
                    raise ValidationError(
                        f"{section} evidence capture does not belong to this batch"
                    )
            connection.execute(
                """
                UPDATE offline_batches
                SET manual_readings_json = ?, report_confirmed_at = NULL
                WHERE batch_id = ?
                """,
                (json.dumps(readings, ensure_ascii=False), batch_id),
            )
            return self._get_offline_batch(connection, batch_id)

    def confirm_offline_batch_detection(self, batch_id: str) -> dict[str, Any]:
        """确认并原子地把预检批次放入后台队列；重复请求保持幂等。"""

        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT status, detection_confirmed_at, sensor_status
                FROM offline_batches WHERE batch_id = ?
                """,
                (batch_id,),
            ).fetchone()
            if row is None:
                raise CaptureNotFoundError(batch_id)
            status = str(row["status"])
            if status == "awaiting_detection_confirmation":
                if row["sensor_status"] == "running":
                    raise BatchStateConflictError("传感器正在归档，请稍后确认检测")
                now = datetime.now(timezone.utc).isoformat()
                connection.execute(
                    """
                    UPDATE offline_batches
                    SET status = 'queued', queued_at = ?,
                        detection_confirmed_at = ?, report_confirmed_at = NULL,
                        started_at = NULL, finished_at = NULL, error = NULL
                    WHERE batch_id = ?
                    """,
                    (now, now, batch_id),
                )
            elif row["detection_confirmed_at"] is None:
                raise BatchStateConflictError(
                    f"offline batch cannot start detection from status: {status}"
                )
            # 已确认且已排队、运行或完成时直接返回，避免双击造成重复任务。
            return self._get_offline_batch(connection, batch_id)

    def confirm_offline_batch_report(self, batch_id: str) -> dict[str, Any]:
        """确认当前终态且全部抓拍均已处理完成的批次可以生成报告；重复请求保持幂等。"""

        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT status, capture_total, capture_succeeded, capture_failed,
                       report_confirmed_at, sensor_status, gas_row_count, thermal_frame_count
                FROM offline_batches WHERE batch_id = ?
                """,
                (batch_id,),
            ).fetchone()
            if row is None:
                raise CaptureNotFoundError(batch_id)
            status = str(row["status"])
            if status not in _TERMINAL_BATCH_STATUSES:
                raise BatchStateConflictError(
                    f"offline batch results cannot be confirmed from status: {status}"
                )
            item_stats = self._batch_item_stats(connection, batch_id)
            if not self._is_batch_processing_complete(dict(row), item_stats):
                raise BatchStateConflictError(
                    "offline batch has unfinished or inconsistent capture items and cannot confirm report"
                )
            if row["report_confirmed_at"] is None:
                connection.execute(
                    """
                    UPDATE offline_batches SET report_confirmed_at = ?
                    WHERE batch_id = ?
                    """,
                    (datetime.now(timezone.utc).isoformat(), batch_id),
                )
            return self._get_offline_batch(connection, batch_id)

    def invalidate_report_confirmation_for_capture(self, capture_id: str) -> list[str]:
        """抓拍结果变化时撤销其所属批次的报告确认。"""

        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT batch_id FROM batch_capture_items
                WHERE capture_id = ?
                """,
                (capture_id,),
            ).fetchall()
            batch_ids = [str(row["batch_id"]) for row in rows]
            connection.execute(
                """
                UPDATE offline_batches SET report_confirmed_at = NULL
                WHERE batch_id IN (
                    SELECT batch_id FROM batch_capture_items WHERE capture_id = ?
                )
                """,
                (capture_id,),
            )
        return batch_ids

    def reset_interrupted_offline_batches(
        self, *, exclude_sensor_batch_ids: Sequence[str] = ()
    ) -> int:
        """服务重启后把处理中批次、单项以及中断的传感器归档恢复到可继续状态。"""

        excluded = [str(bid) for bid in exclude_sensor_batch_ids if bid]
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                UPDATE batch_capture_items SET status = 'pending'
                WHERE status = 'running'
                  AND batch_id IN (
                      SELECT batch_id FROM offline_batches WHERE status = 'running'
                  )
                """
            )
            batch_cursor = connection.execute(
                """
                UPDATE offline_batches
                SET status = 'queued', started_at = NULL, finished_at = NULL,
                    error = NULL,
                    sensor_status = CASE
                        WHEN sensor_status = 'running' THEN 'pending'
                        ELSE sensor_status
                    END
                WHERE status = 'running'
                """
            )
            if excluded:
                placeholders = ", ".join("?" for _ in excluded)
                sensor_cursor = connection.execute(
                    f"""
                    UPDATE offline_batches
                    SET sensor_status = 'pending'
                    WHERE sensor_status = 'running'
                      AND status IN ('awaiting_detection_confirmation', 'queued')
                      AND batch_id NOT IN ({placeholders})
                    """,
                    excluded,
                )
            else:
                sensor_cursor = connection.execute(
                    """
                    UPDATE offline_batches
                    SET sensor_status = 'pending'
                    WHERE sensor_status = 'running'
                      AND status IN ('awaiting_detection_confirmation', 'queued')
                    """
                )
        return int(batch_cursor.rowcount) + int(sensor_cursor.rowcount)

    def claim_next_offline_batch(self) -> dict[str, Any] | None:
        """以 SQLite 写锁原子领取最早排队的批次。"""

        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT batch_id FROM offline_batches
                WHERE status = 'queued'
                ORDER BY queued_at, batch_id
                LIMIT 1
                """
            ).fetchone()
            if row is None:
                return None
            now = datetime.now(timezone.utc).isoformat()
            connection.execute(
                """
                UPDATE offline_batches
                SET status = 'running', started_at = ?, finished_at = NULL, error = NULL
                WHERE batch_id = ?
                """,
                (now, row["batch_id"]),
            )
            return self._get_offline_batch(
                connection, str(row["batch_id"]), include_items=False
            )

    def pending_offline_items(self, batch_id: str) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT relative_path, capture_id, status, error
                FROM batch_capture_items
                WHERE batch_id = ? AND status = 'pending'
                ORDER BY relative_path
                """,
                (batch_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _refresh_offline_batch_counts(
        connection: sqlite3.Connection, batch_id: str
    ) -> tuple[int, int]:
        """在既有事务连接内重算并写回批次成功、失败抓拍数，不提交或关闭连接。"""

        row = connection.execute(
            """
            SELECT
                SUM(CASE WHEN status = 'succeeded' THEN 1 ELSE 0 END) AS succeeded,
                SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed
            FROM batch_capture_items WHERE batch_id = ?
            """,
            (batch_id,),
        ).fetchone()
        succeeded = int(row["succeeded"] or 0)
        failed = int(row["failed"] or 0)
        connection.execute(
            """
            UPDATE offline_batches
            SET capture_succeeded = ?, capture_failed = ?
            WHERE batch_id = ?
            """,
            (succeeded, failed, batch_id),
        )
        return succeeded, failed

    def update_offline_item(
        self,
        batch_id: str,
        relative_path: str,
        *,
        status: str,
        capture_id: str | None = None,
        error: str | None = None,
    ) -> None:
        if status not in {"pending", "running", "succeeded", "failed"}:
            raise ValidationError(f"invalid offline item status: {status}")
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            previous = connection.execute(
                """
                SELECT status FROM batch_capture_items
                WHERE batch_id = ? AND relative_path = ?
                """,
                (batch_id, relative_path),
            ).fetchone()
            connection.execute(
                """
                UPDATE batch_capture_items
                SET status = ?, capture_id = COALESCE(?, capture_id), error = ?
                WHERE batch_id = ? AND relative_path = ?
                """,
                (status, capture_id, error, batch_id, relative_path),
            )
            previous_status = str(previous["status"]) if previous is not None else None
            # pending 与 running 之间的切换不影响成功/失败汇总，避免冗余全量统计。
            if previous is not None and (
                previous_status in _COUNTED_ITEM_STATUSES
                or status in _COUNTED_ITEM_STATUSES
            ):
                self._refresh_offline_batch_counts(connection, batch_id)

    def refresh_offline_batch_counts(self, batch_id: str) -> None:
        with self._connection() as connection:
            self._refresh_offline_batch_counts(connection, batch_id)

    def finish_offline_batch(self, batch_id: str, error: str | None = None) -> dict[str, Any]:
        """在同一写事务内刷新计数、判定最终状态并落库，失败时完整回滚。"""

        now = datetime.now(timezone.utc).isoformat()
        effective_error = error[:2000] if error else None
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT sensor_status, warning_count, gas_row_count, thermal_frame_count
                FROM offline_batches WHERE batch_id = ?
                """,
                (batch_id,),
            ).fetchone()
            if row is None:
                raise CaptureNotFoundError(batch_id)
            succeeded, failed = self._refresh_offline_batch_counts(connection, batch_id)
            unfinished_row = connection.execute(
                """
                SELECT COUNT(*) AS unfinished
                FROM batch_capture_items
                WHERE batch_id = ? AND status NOT IN ('succeeded', 'failed')
                """,
                (batch_id,),
            ).fetchone()
            unfinished = int(unfinished_row["unfinished"] or 0)
            sensor_failed = str(row["sensor_status"]) == "failed"
            warning_count = int(row["warning_count"] or 0)
            if effective_error or unfinished or self._sensors_unfinished(dict(row)) or (not succeeded and failed):
                status = "failed"
            elif failed or sensor_failed or warning_count:
                status = "completed_with_errors"
            else:
                status = "completed"
            connection.execute(
                """
                UPDATE offline_batches
                SET status = ?, finished_at = ?, error = ?
                WHERE batch_id = ?
                """,
                (status, now, effective_error, batch_id),
            )
            return self._get_offline_batch(connection, batch_id)

    def fail_claimed_batch(self, batch: dict[str, Any], error: str) -> bool:
        """汇总不可写时，只终止同一次领取的任务，保留明细用于人工重试。"""
        with self._connection() as connection:
            cursor = connection.execute(
                """
                UPDATE offline_batches SET status='failed', error=?, finished_at=?,
                    report_confirmed_at=NULL
                WHERE batch_id=? AND status='running' AND started_at IS ?
                      AND detection_confirmed_at IS ?
                """,
                (error[:2000], datetime.now(timezone.utc).isoformat(), batch["batch_id"],
                 batch["started_at"], batch["detection_confirmed_at"]),
            )
            return cursor.rowcount == 1

    def retry_offline_batch(self, batch_id: str) -> dict[str, Any]:
        """在同一写事务内校验状态、重置失败及异常遗留 running 项、清空确认标记并刷新统计。"""

        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM offline_batches WHERE batch_id = ?", (batch_id,)
            ).fetchone()
            if row is None:
                raise CaptureNotFoundError(batch_id)
            if str(row["status"]) in {"awaiting_detection_confirmation", "queued", "running"}:
                return self._get_offline_batch(connection, batch_id)
            try:
                diagnostics = list(json.loads(row["diagnostics_json"]) or [])
            except (json.JSONDecodeError, TypeError):
                diagnostics = []
            if str(row["sensor_status"]) == "failed":
                diagnostics = [
                    item
                    for item in diagnostics
                    if item.get("scope") not in {"sensors", "gas", "thermal"}
                ]
            connection.execute(
                """
                UPDATE batch_capture_items
                SET status = 'pending', error = NULL
                WHERE batch_id = ? AND status IN ('failed', 'running')
                """,
                (batch_id,),
            )
            connection.execute(
                """
                UPDATE offline_batches
                SET status = 'awaiting_detection_confirmation', started_at = NULL,
                    finished_at = NULL, error = NULL,
                    detection_confirmed_at = NULL, report_confirmed_at = NULL,
                    warning_count = ?, diagnostics_json = ?,
                    sensor_status = CASE
                        WHEN sensor_status IN ('failed', 'running') THEN 'pending'
                        ELSE sensor_status
                    END
                WHERE batch_id = ?
                """,
                (
                    len(diagnostics),
                    json.dumps(diagnostics, ensure_ascii=False),
                    batch_id,
                ),
            )
            self._refresh_offline_batch_counts(connection, batch_id)
            return self._get_offline_batch(connection, batch_id)

    def requeue_running_offline_batch(self, batch_id: str) -> None:
        """在服务正常关闭或遇到数据库异常时保留已完成项，并仅把当前批次放回队列。"""

        now = datetime.now(timezone.utc).isoformat()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                UPDATE batch_capture_items SET status = 'pending'
                WHERE batch_id = ? AND status = 'running'
                """,
                (batch_id,),
            )
            connection.execute(
                """
                UPDATE offline_batches
                SET status = 'queued', queued_at = ?, started_at = NULL,
                    finished_at = NULL, error = NULL,
                    sensor_status = CASE
                        WHEN sensor_status = 'running' THEN 'pending'
                        ELSE sensor_status
                    END
                WHERE batch_id = ? AND status = 'running'
                """,
                (now, batch_id),
            )

    def offline_queue_counts(self) -> dict[str, int]:
        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT
                    SUM(CASE WHEN status = 'queued' THEN 1 ELSE 0 END) AS queued,
                    SUM(CASE WHEN status = 'running' THEN 1 ELSE 0 END) AS running
                FROM offline_batches
                """
            ).fetchone()
        return {
            "offline_batches_queued": int(row["queued"] or 0),
            "offline_batches_running": int(row["running"] or 0),
        }

    def delete_offline_batch(self, batch_id: str) -> dict[str, Any]:
        """删除一个已登记批次及其内部抓拍、传感器和归档数据。"""

        with self._connection() as connection:
            row = connection.execute(
                "SELECT status FROM offline_batches WHERE batch_id = ?", (batch_id,)
            ).fetchone()
            if row is None:
                raise CaptureNotFoundError(batch_id)
            status = str(row["status"])
            if status in _ACTIVE_BATCH_STATUSES:
                raise BatchStateConflictError(
                    f"offline batch cannot be deleted while {status}"
                )
            capture_rows = connection.execute(
                """
                SELECT DISTINCT capture_id FROM batch_capture_items
                WHERE batch_id = ? AND capture_id IS NOT NULL
                """,
                (batch_id,),
            ).fetchall()
            capture_ids = [str(item["capture_id"]) for item in capture_rows]
            deleted_capture_ids: list[str] = []
            preserved_capture_ids: list[str] = []
            for capture_id in capture_ids:
                shared = connection.execute(
                    """
                    SELECT 1 FROM batch_capture_items
                    WHERE capture_id = ? AND batch_id <> ? LIMIT 1
                    """,
                    (capture_id, batch_id),
                ).fetchone()
                if shared is not None:
                    preserved_capture_ids.append(capture_id)
                    continue
                for table in ("corrections", "objects", "images"):
                    connection.execute(
                        f"DELETE FROM {table} WHERE capture_id = ?", (capture_id,)
                    )
                connection.execute(
                    "DELETE FROM captures WHERE capture_id = ?", (capture_id,)
                )
                deleted_capture_ids.append(capture_id)
            # batch_capture_items 与 sensor_samples 由外键级联删除。
            connection.execute(
                "DELETE FROM offline_batches WHERE batch_id = ?", (batch_id,)
            )

        cleanup_warnings: list[str] = []
        for capture_id in deleted_capture_ids:
            for root in (self.incoming_root, self.processed_root, self.evidence_root):
                cleanup_warnings.extend(
                    self._cleanup_owned_directory(root, capture_id)
                )
        cleanup_warnings.extend(
            self._cleanup_owned_directory(self.imported_batches_root, batch_id)
        )
        return {
            "batch_id": batch_id,
            "deleted": True,
            "deleted_capture_ids": deleted_capture_ids,
            "preserved_shared_capture_ids": preserved_capture_ids,
            "source_deleted": False,
            "cleanup_warnings": cleanup_warnings,
        }
