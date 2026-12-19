"""传感器归档领取、原子替换和读取。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

from .errors import CaptureNotFoundError
from .storage_sqlite import SQLiteStore


class SensorStore(SQLiteStore):
    def replace_sensor_samples(
        self,
        batch_id: str,
        samples: Sequence[dict[str, Any]],
        *,
        gas_row_count: int,
        thermal_frame_count: int,
        diagnostics: Sequence[dict[str, Any]],
    ) -> None:
        columns = (
            "batch_id", "sample_key", "sample_type", "captured_at", "sample_id",
            "ch4_value", "ch4_unit", "ch4_status",
            "o2_value", "o2_unit", "o2_status",
            "co_value", "co_unit", "co_status",
            "h2s_value", "h2s_unit", "h2s_status",
            "gas_overall_status", "gas_error", "raw_row_json", "thermal_stored_path",
            "thermal_sha256", "thermal_minimum_c", "thermal_maximum_c",
            "thermal_average_c", "thermal_metadata_status",
            "visible_capture_id", "warning",
        )
        with self._connection() as connection:
            connection.execute(
                "DELETE FROM sensor_samples WHERE batch_id = ?", (batch_id,)
            )
            connection.executemany(
                f"INSERT INTO sensor_samples ({', '.join(columns)}) "
                f"VALUES ({', '.join('?' for _ in columns)})",
                [
                    tuple(
                        batch_id if column == "batch_id" else sample.get(column)
                        for column in columns
                    )
                    for sample in samples
                ],
            )
            existing = connection.execute(
                "SELECT diagnostics_json FROM offline_batches WHERE batch_id = ?",
                (batch_id,),
            ).fetchone()
            prior = json.loads(existing["diagnostics_json"]) if existing else []
            combined = [*prior, *diagnostics]
            connection.execute(
                """
                UPDATE offline_batches
                SET sensor_status = 'completed', gas_row_count = ?,
                    thermal_frame_count = ?, warning_count = ?,
                    diagnostics_json = ?
                WHERE batch_id = ?
                """,
                (
                    gas_row_count,
                    thermal_frame_count,
                    len(combined),
                    json.dumps(combined, ensure_ascii=False),
                    batch_id,
                ),
            )

    def mark_sensor_import_running(self, batch_id: str) -> None:
        with self._connection() as connection:
            connection.execute(
                "UPDATE offline_batches SET sensor_status = 'running' WHERE batch_id = ?",
                (batch_id,),
            )

    def claim_sensor_import(self, batch_id: str) -> bool:
        """原子将待导入/失败的传感器状态切换为 running；并发重复导入仅一个成功领取。"""

        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT sensor_status FROM offline_batches WHERE batch_id = ?",
                (batch_id,),
            ).fetchone()
            if row is None:
                raise CaptureNotFoundError(batch_id)
            if str(row["sensor_status"]) in {"completed", "running"}:
                return False
            connection.execute(
                """
                UPDATE offline_batches SET sensor_status = 'running'
                WHERE batch_id = ? AND sensor_status NOT IN ('completed', 'running')
                """,
                (batch_id,),
            )
            return True

    def reset_sensor_import_running(self, batch_id: str) -> bool:
        """仅在传感器导入因数据库异常中断且仍为 running 时恢复为 pending，不清除已完成记录。"""

        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                """
                UPDATE offline_batches SET sensor_status = 'pending'
                WHERE batch_id = ? AND sensor_status = 'running'
                """,
                (batch_id,),
            )
            return int(cursor.rowcount) > 0

    def heat_source_image_path(self, batch_id: str, sample_key: str) -> Path | None:
        from .thermal_analysis import THERMAL_THRESHOLD_C

        with self._connection() as connection:
            row = connection.execute(
                """SELECT thermal_stored_path FROM sensor_samples
                   WHERE batch_id = ? AND sample_key = ? AND thermal_maximum_c > ?
                   AND COALESCE(thermal_metadata_status, '') IN ('', 'valid')""",
                (batch_id, sample_key, THERMAL_THRESHOLD_C),
            ).fetchone()
        return Path(row[0]) if row and row[0] else None

    def sensor_samples_for_batch(self, batch_id: str) -> list[dict[str, Any]]:
        """按时间返回结构化传感器样本，供后续气体/热像模块直接消费。"""

        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT * FROM sensor_samples
                WHERE batch_id = ?
                ORDER BY captured_at, sample_key
                """,
                (batch_id,),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            raw = item.pop("raw_row_json", None)
            item["raw_gas_row"] = json.loads(raw) if raw else None
            result.append(item)
        return result

    def mark_sensor_import_failed(self, batch_id: str, error: str) -> None:
        diagnostic = {"scope": "sensors", "level": "error", "message": error[:2000]}
        with self._connection() as connection:
            row = connection.execute(
                "SELECT diagnostics_json FROM offline_batches WHERE batch_id = ?",
                (batch_id,),
            ).fetchone()
            diagnostics = json.loads(row["diagnostics_json"]) if row else []
            diagnostics.append(diagnostic)
            connection.execute(
                """
                UPDATE offline_batches
                SET sensor_status = 'failed', warning_count = ?, diagnostics_json = ?
                WHERE batch_id = ?
                """,
                (len(diagnostics), json.dumps(diagnostics, ensure_ascii=False), batch_id),
            )
