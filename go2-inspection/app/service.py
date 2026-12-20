"""协调幂等校验、文件入库和视觉推理的应用服务。"""

from __future__ import annotations

from dataclasses import replace
import logging
import sqlite3
from threading import RLock
from uuid import uuid4
from typing import Any, Callable, Mapping, Sequence, TYPE_CHECKING

from .annotation import annotate_image
from .domain import BoundingBox, CaptureMetadata
from .errors import ReportNotReadyError, ValidationError
from .inference import detector_runtime_mode
from .pipeline import InspectionPipeline
from .patrol_store import PatrolStore
from .reporting import build_batch_report, render_gas_log_csv, render_report_html
from .result_summary import build_recognition_summary
from .runtime_settings import RuntimeSettingsManager
from .station_numbers import is_allowed_station_number
from .storage import CaptureRepository, run_with_sqlite_lock_retry

if TYPE_CHECKING:
    from .offline_import import OfflineBatchManager

LOGGER = logging.getLogger(__name__)


class InspectionService:
    """串联存储层与检测流水线，对 HTTP 层提供稳定的业务接口。"""

    def __init__(
        self,
        repository: CaptureRepository,
        pipeline: InspectionPipeline,
        max_image_bytes: int,
        runtime_settings: RuntimeSettingsManager | None = None,
        apply_runtime_settings: Callable[[Mapping[str, Any]], None] | None = None,
        inference_status_provider: Callable[[], Mapping[str, Any]] | None = None,
        report_team_name: str = "",
        report_track_name: str = "",
    ) -> None:
        self.repository = repository
        self.pipeline = pipeline
        self.max_image_bytes = max_image_bytes
        self.runtime_settings = runtime_settings
        self._apply_runtime_settings = apply_runtime_settings
        self._inference_status_provider = inference_status_provider
        self._runtime_lock = RLock()
        self.patrol_store = PatrolStore(repository)
        self.report_team_name = report_team_name.strip()
        self.report_track_name = report_track_name.strip()
        self.offline_batches: OfflineBatchManager | None = None

    def attach_offline_batches(self, manager: "OfflineBatchManager") -> None:
        self.offline_batches = manager

    def start_background_services(self) -> None:
        if self.offline_batches is not None:
            self.offline_batches.start()

    def stop_background_services(self) -> None:
        if self.offline_batches is not None:
            self.offline_batches.stop()

    def ingest_capture(
        self,
        metadata: CaptureMetadata,
        images: Sequence[tuple[str, bytes]],
    ) -> dict[str, Any]:
        """接收一次抓拍；相同 capture_id 的重传直接返回既有结果。"""

        # GO2 断网补传可能重复提交同一任务，以 capture_id 作为幂等键避免重复推理。
        if self.repository.capture_exists(metadata.capture_id):
            self.repository.assert_replay_matches(metadata, images)
            existing = self.get_capture(metadata.capture_id)
            existing["idempotent_replay"] = True
            return existing

        image_paths = self.repository.save_capture(
            metadata, images, self.max_image_bytes
        )
        try:
            with self._runtime_lock:
                parameters = self._processing_parameters()
                result = self.pipeline.process(metadata, image_paths)
                result.processing_parameters = parameters
        except Exception as exc:
            # 仅在流水线处理失败时记录抓拍错误，避免把数据库保存故障误标为模型失败。
            try:
                run_with_sqlite_lock_retry(
                    lambda: self.repository.save_error(metadata.capture_id, str(exc)),
                    logger=LOGGER,
                    operation_name=f"save_error({metadata.capture_id})",
                )
            except sqlite3.Error as db_exc:
                LOGGER.error(
                    "抓拍 %s 写入失败状态时发生数据库异常（原始错误：%s；数据库错误：%s）",
                    metadata.capture_id,
                    exc,
                    db_exc,
                )
            raise
        run_with_sqlite_lock_retry(
            lambda: self.repository.save_result(result),
            logger=LOGGER,
            operation_name=f"save_result({metadata.capture_id})",
        )
        return self.get_capture(metadata.capture_id)

    def get_capture(self, capture_id: str) -> dict[str, Any]:
        capture = self.repository.get_capture(capture_id)
        return self._attach_recognition_summary(capture)

    def delete_capture(self, capture_id: str) -> dict[str, Any]:
        """删除一条巡检任务及其关联文件。"""

        return self.repository.delete_capture(capture_id)

    def reset_visual_sequence(self, batch_id: str) -> None:
        with self._runtime_lock:
            self.pipeline.reset_visual_sequence(batch_id)

    def restore_capture_sequence(self, batch_id: str, capture_id: str, capture: Mapping[str, Any]) -> None:
        """批次续跑时重放已处理抓拍的编号牌结果。"""

        station = ((capture.get("result") or {}).get("modules") or {}).get("station_number")
        if not station or station.get("number") != 5:
            return
        metadata = self.repository.get_metadata(capture_id)
        with self._runtime_lock:
            self.pipeline.observe_station_number(replace(metadata, batch_id=batch_id), station)

    def list_offline_batches(self) -> dict[str, Any]:
        if self.offline_batches is None:
            raise ValidationError("offline batch service is not configured")
        return self.offline_batches.discover_batches()

    def delete_offline_batch(self, batch_id: str) -> dict[str, Any]:
        """删除已登记批次及系统内部归档，保留收件箱源文件。"""

        if self.offline_batches is None:
            raise ValidationError("offline batch service is not configured")
        return self.repository.delete_offline_batch(batch_id)

    def queue_offline_batch(self, batch_id: str) -> dict[str, Any]:
        if self.offline_batches is None:
            raise ValidationError("offline batch service is not configured")
        return self.offline_batches.queue_import(batch_id)

    def confirm_offline_batch_detection(self, batch_id: str) -> dict[str, Any]:
        if self.offline_batches is None:
            raise ValidationError("offline batch service is not configured")
        return self.offline_batches.confirm_detection(batch_id)

    def confirm_offline_batch_report(self, batch_id: str) -> dict[str, Any]:
        if self.offline_batches is None:
            raise ValidationError("offline batch service is not configured")
        if self.patrol_store.has(batch_id):
            self.patrol_store.validate_report(batch_id)
        return self.offline_batches.confirm_report(batch_id)

    def get_offline_batch(self, batch_id: str) -> dict[str, Any]:
        if self.offline_batches is None:
            raise ValidationError("offline batch service is not configured")
        return self._attach_batch_reading_context(
            self.offline_batches.get_batch(batch_id)
        )

    def update_offline_batch_readings(
        self, batch_id: str, payload: Mapping[str, Any]
    ) -> dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise ValidationError("manual readings payload must be an object")
        allowed = {"substation", "pump_room"}
        if set(payload) - allowed:
            raise ValidationError("manual readings contain unknown sections")
        substation = payload.get("substation") or {}
        pump_room = payload.get("pump_room") or {}
        if not isinstance(substation, Mapping) or not isinstance(pump_room, Mapping):
            raise ValidationError("manual reading sections must be objects")
        if set(substation) - {"digital_reading", "evidence_capture_id"}:
            raise ValidationError("substation contains unknown fields")
        if set(pump_room) - {"analog_readings", "evidence_capture_id"}:
            raise ValidationError("pump_room contains unknown fields")
        analog_values = pump_room.get("analog_readings", [None, None, None])
        if not isinstance(analog_values, list) or len(analog_values) != 3:
            raise ValidationError("pump_room.analog_readings must contain exactly 3 values")
        readings = {
            "substation": {
                "digital_reading": self._manual_reading_text(
                    substation.get("digital_reading")
                ),
                "evidence_capture_id": self._optional_identifier(
                    substation.get("evidence_capture_id")
                ),
            },
            "pump_room": {
                "analog_readings": [
                    self._manual_reading_text(value) for value in analog_values
                ],
                "evidence_capture_id": self._optional_identifier(
                    pump_room.get("evidence_capture_id")
                ),
            },
        }
        saved = self.repository.save_offline_batch_manual_readings(batch_id, readings)
        return self._attach_batch_reading_context(saved)

    def retry_offline_batch(self, batch_id: str) -> dict[str, Any]:
        if self.offline_batches is None:
            raise ValidationError("offline batch service is not configured")
        if self.patrol_store.has(batch_id):
            raise ValidationError("实时巡检请在抓拍详情中单张重新识别")
        return self.offline_batches.retry_batch(batch_id)

    def _attach_batch_reading_context(self, batch: dict[str, Any]) -> dict[str, Any]:
        candidates: list[dict[str, Any]] = []
        best_substation: tuple[float, str] | None = None
        best_pump: tuple[float, str] | None = None
        for item in batch.get("items") or []:
            capture_id = item.get("capture_id")
            if item.get("status") != "succeeded" or not capture_id:
                continue
            try:
                capture = self.repository.get_capture(str(capture_id))
            except Exception:
                continue
            result = capture.get("result") or {}
            objects = result.get("objects") or []
            sub_score = max(
                (
                    float(obj.get("confidence") or 0.0)
                    for obj in objects
                    if obj.get("type") == "digital_meter"
                ),
                default=0.0,
            )
            pump_score = max(
                (
                    float(obj.get("confidence") or 0.0)
                    for obj in objects
                    if obj.get("type") == "analog_meter"
                ),
                default=0.0,
            )
            candidates.append(
                {
                    "capture_id": str(capture_id),
                    "capture_time": capture.get("capture_time"),
                    "substation_score": round(sub_score, 6),
                    "pump_score": round(pump_score, 6),
                }
            )
            if best_substation is None or sub_score > best_substation[0]:
                best_substation = (sub_score, str(capture_id))
            if best_pump is None or pump_score > best_pump[0]:
                best_pump = (pump_score, str(capture_id))
        batch["evidence_candidates"] = candidates
        batch["recommended_evidence"] = {
            "substation": best_substation[1] if best_substation and best_substation[0] > 0 else None,
            "pump_room": best_pump[1] if best_pump and best_pump[0] > 0 else None,
        }
        return batch

    @staticmethod
    def _manual_reading_text(value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        if len(text) > 64:
            raise ValidationError("manual reading must be at most 64 characters")
        return text

    @staticmethod
    def _optional_identifier(value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        if len(text) > 128:
            raise ValidationError("capture id is too long")
        return text

    def generate_offline_batch_report(self, batch_id: str) -> bytes:
        """按需生成整批自包含 HTML 报告。"""

        if self.offline_batches is None:
            raise ValidationError("offline batch service is not configured")
        batch = self.offline_batches.get_batch(batch_id)
        if batch["status"] not in {"completed", "completed_with_errors", "failed"}:
            raise ReportNotReadyError("offline batch detection is not complete")
        if not batch.get("report_confirmed_at"):
            raise ReportNotReadyError("offline batch report has not been confirmed")
        if not batch.get("report_available"):
            raise ReportNotReadyError(
                "offline batch has unfinished or inconsistent capture items"
            )
        if self.patrol_store.has(batch_id):
            return self.patrol_store.report(batch_id)
        if not self.report_team_name:
            raise ValidationError("请先在 configs/app.json 中配置 report.team_name")
        report = build_batch_report(self.repository, batch_id)
        return render_report_html(
            report, self.report_team_name, self.report_track_name
        )

    def generate_offline_batch_gas_log(self, batch_id: str) -> bytes:
        """导出与正式报告分离的当前中文七列气体日志。"""

        if self.offline_batches is None:
            raise ValidationError("offline batch service is not configured")
        batch = self.offline_batches.get_batch(batch_id)
        if batch["status"] not in {"completed", "completed_with_errors", "failed"}:
            raise ReportNotReadyError("offline batch detection is not complete")
        if self.patrol_store.has(batch_id):
            from .reporting import render_sensor_csv
            return render_sensor_csv(self.repository.sensor_samples_for_batch(batch_id))
        report = build_batch_report(self.repository, batch_id)
        return render_gas_log_csv(report)

    def list_captures(
        self,
        *,
        status: str | None = None,
        station_id: str | None = None,
        capture_id: str | None = None,
        source_batch_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        if status not in {None, "received", "processed", "failed"}:
            raise ValidationError("status must be received, processed or failed")
        if not 1 <= limit <= 500:
            raise ValidationError("limit must be between 1 and 500")
        if offset < 0:
            raise ValidationError("offset cannot be negative")
        result = self.repository.list_captures(
            status=status,
            station_id=station_id,
            capture_id=capture_id,
            source_batch_id=source_batch_id,
            limit=limit,
            offset=offset,
        )
        effective_results = self.repository.effective_results(
            [item["capture_id"] for item in result["items"]]
        )
        # 人工修正不覆盖模型原始 objects 表；列表中对已修正记录显示有效对象数。
        for item in result["items"]:
            effective_result = effective_results.get(item["capture_id"])
            if item["manually_corrected"]:
                item["object_count"] = len(
                    (effective_result or {}).get("objects") or []
                )
            item["recognition_summary"] = build_recognition_summary(
                capture_status=item["status"],
                result=effective_result,
                error=item.get("error"),
                manually_corrected=item["manually_corrected"],
            )
        return result

    def correct_capture(
        self,
        capture_id: str,
        correction: dict[str, Any],
    ) -> dict[str, Any]:
        """验证并保存人工修正，自动保留原始推理结果和审计历史。"""

        existing = self.repository.get_capture(capture_id)
        result = existing.get("result")
        if not isinstance(result, dict):
            raise ValidationError("capture has no result to correct")
        operator = str(correction.get("operator", "")).strip()
        if not operator or len(operator) > 100:
            raise ValidationError("operator is required and must be at most 100 characters")
        reason_value = correction.get("reason")
        reason = str(reason_value).strip() if reason_value is not None else None
        if reason and len(reason) > 1000:
            raise ValidationError("reason must be at most 1000 characters")
        if "objects" not in correction:
            raise ValidationError("correction.objects is required")
        objects = correction["objects"]
        if not isinstance(objects, list):
            raise ValidationError("correction.objects must be a list")
        normalized_objects = [
            self._validate_corrected_object(item, index)
            for index, item in enumerate(objects)
        ]
        corrected_result = {
            **result,
            "objects": normalized_objects,
            "warnings": list(result.get("warnings") or [])
            + ["manually_corrected"],
        }
        # 先撤销报告确认，避免并发下载在结果变化后沿用旧确认状态。
        self.repository.invalidate_report_confirmation_for_capture(capture_id)
        if self.patrol_store.has(existing.get("source_batch_id")):
            path = self.repository.processed_root / capture_id / f"review-{uuid4().hex}.jpg"
            annotate_image(self.repository.registered_image_path(capture_id, 0), path, normalized_objects)
            corrected_result["annotated_image"] = str(path)
        self.repository.save_correction(
            capture_id,
            corrected_result,
            operator=operator,
            reason=reason,
        )
        return self.get_capture(capture_id)

    def override_station_number(
        self,
        capture_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        """人工设置或恢复编号模块结果。"""

        existing = self.repository.get_capture(capture_id)
        result = existing.get("result")
        if not isinstance(result, dict):
            raise ValidationError("capture has no result to correct")
        operator = str(payload.get("operator", "")).strip()
        if not operator or len(operator) > 100:
            raise ValidationError("operator is required and must be at most 100 characters")
        reason_value = payload.get("reason")
        reason = str(reason_value).strip() if reason_value is not None else None
        if reason and len(reason) > 1000:
            raise ValidationError("reason must be at most 1000 characters")

        number = payload.get("number")
        modules = dict(result.get("modules") or {})
        warnings = [
            value for value in list(result.get("warnings") or [])
            if value not in {"station_number_manually_overridden", "station_number_model_restored"}
        ]
        if number is None:
            raw = existing.get("original_result")
            if not isinstance(raw, Mapping):
                raw = result
            raw_modules = raw.get("modules") if isinstance(raw, Mapping) else None
            station = (
                dict(raw_modules.get("station_number") or {})
                if isinstance(raw_modules, Mapping)
                else {}
            )
            modules["station_number"] = station
            warnings.append("station_number_model_restored")
            audit_reason = reason or "恢复编号模型结果"
        else:
            if not is_allowed_station_number(number):
                raise ValidationError("station number must be an integer between 1 and 5")
            station = {
                "enabled": True,
                "status": "confirmed",
                "number": int(number),
                "confidence": 1.0,
                "reason": "manual_station_number_override",
                "source": "manual",
            }
            modules["station_number"] = station
            warnings.append("station_number_manually_overridden")
            audit_reason = reason or f"人工确认编号为 {int(number)}"

        modules.pop("coal_rule", None)
        modules.pop("cloth_rule", None)
        corrected_result = {**result, "modules": modules, "warnings": warnings}
        self.repository.invalidate_report_confirmation_for_capture(capture_id)
        self.repository.save_correction(
            capture_id,
            corrected_result,
            operator=operator,
            reason=audit_reason,
        )
        return self.get_capture(capture_id)

    def reprocess_capture(self, capture_id: str) -> dict[str, Any]:
        """使用当前模型和配置重跑既有原图，并停用旧人工修正但保留审计。"""

        self.repository.invalidate_report_confirmation_for_capture(capture_id)
        metadata = self.repository.get_metadata(capture_id)
        image_paths = self.repository.image_paths(capture_id)
        try:
            with self._runtime_lock:
                parameters = self._processing_parameters()
                result = self.pipeline.process(metadata, image_paths)
                result.processing_parameters = parameters
        except Exception as exc:
            try:
                run_with_sqlite_lock_retry(
                    lambda: self.repository.save_error(capture_id, str(exc)),
                    logger=LOGGER,
                    operation_name=f"save_error({capture_id})",
                )
            except sqlite3.Error as db_exc:
                LOGGER.error(
                    "抓拍 %s 重处理写入失败状态时发生数据库异常（原始错误：%s；数据库错误：%s）",
                    capture_id,
                    exc,
                    db_exc,
                )
            if metadata.is_live_patrol:
                self.patrol_store.reprocessed(metadata.batch_id, capture_id, str(exc))
            raise
        run_with_sqlite_lock_retry(
            lambda: self.repository.save_result(result, deactivate_corrections=True),
            logger=LOGGER,
            operation_name=f"save_result({capture_id})",
        )
        if metadata.is_live_patrol:
            self.patrol_store.reprocessed(metadata.batch_id, capture_id)
        return self.get_capture(capture_id)

    @staticmethod
    def _attach_recognition_summary(capture: dict[str, Any]) -> dict[str, Any]:
        capture["recognition_summary"] = build_recognition_summary(
            capture_status=capture["status"],
            result=capture.get("result"),
            error=capture.get("error"),
            manually_corrected=bool(capture.get("manually_corrected")),
        )
        return capture

    def export_captures(
        self,
        *,
        status: str | None = None,
        station_id: str | None = None,
        source_batch_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """输出扁平记录；每个识别目标一行，无目标抓拍仍保留一行。"""

        rows: list[dict[str, Any]] = []
        offset = 0
        while True:
            summaries = self.list_captures(
                status=status,
                station_id=station_id,
                source_batch_id=source_batch_id,
                limit=500,
                offset=offset,
            )
            for summary in summaries["items"]:
                capture = self.repository.get_capture(summary["capture_id"])
                result = capture.get("result") or {}
                objects = result.get("objects") or [None]
                for index, item in enumerate(objects):
                    object_data = item if isinstance(item, dict) else {}
                    rows.append(
                        {
                            "capture_id": capture["capture_id"],
                            "capture_time": capture["capture_time"],
                            "received_at": capture["received_at"],
                            "station_id": capture["station_id"],
                            "camera_id": capture["camera_id"],
                            "source_batch_id": capture.get("source_batch_id"),
                            "status": capture["status"],
                            "pose_frame": capture["robot_pose"].get("frame"),
                            "pose_x_m": capture["robot_pose"].get("x_m"),
                            "pose_y_m": capture["robot_pose"].get("y_m"),
                            "pose_yaw_deg": capture["robot_pose"].get("yaw_deg"),
                            "manually_corrected": capture["manually_corrected"],
                            "object_index": index if item is not None else None,
                            "object_type": object_data.get("type"),
                            "class": object_data.get("class"),
                            "class_cn": object_data.get("class_cn"),
                            "confidence": object_data.get("confidence"),
                            "bbox_xyxy": object_data.get("bbox_xyxy"),
                            "object_json": object_data or None,
                            "error": capture["error"],
                        }
                    )
            offset += len(summaries["items"])
            if offset >= summaries["total"] or not summaries["items"]:
                break
        return rows

    @staticmethod
    def _validate_corrected_object(item: Any, index: int) -> dict[str, Any]:
        if not isinstance(item, dict):
            raise ValidationError(f"correction.objects[{index}] must be an object")
        result = dict(item)
        object_type = str(result.get("type", "")).strip()
        class_id = str(result.get("class", "")).strip()
        if not object_type or not class_id:
            raise ValidationError(
                f"correction.objects[{index}] requires type and class"
            )
        result["type"] = object_type
        result["class"] = class_id
        if "bbox_xyxy" in result and result["bbox_xyxy"] is not None:
            result["bbox_xyxy"] = BoundingBox.from_sequence(
                result["bbox_xyxy"]
            ).to_list()
        confidence = result.get("confidence")
        if confidence is not None:
            try:
                confidence_value = float(confidence)
            except (TypeError, ValueError) as exc:
                raise ValidationError(
                    f"correction.objects[{index}].confidence must be numeric"
                ) from exc
            if not 0.0 <= confidence_value <= 1.0:
                raise ValidationError(
                    f"correction.objects[{index}].confidence must be in [0, 1]"
                )
            result["confidence"] = confidence_value
        return result

    def health(self) -> dict[str, Any]:
        with self._runtime_lock:
            result = {
                "status": "ok",
                "detector": self.pipeline.detector.name,
                "detector_configured": self.pipeline.detector.configured,
                "inference_mode": detector_runtime_mode(self.pipeline.detector),
                **self.repository.health(),
            }
            if self.pipeline.module_registry is not None:
                result["modules"] = self.pipeline.module_registry.describe(
                    detector_configured=self.pipeline.detector.configured
                )
                result["visual_sequence"] = {
                    "switch_number": 5,
                }
        return result

    def get_runtime_settings(self) -> dict[str, Any]:
        if self.runtime_settings is None:
            raise ValidationError("runtime settings are not configured")
        with self._runtime_lock:
            module_status = (
                self.pipeline.module_registry.describe(
                    detector_configured=self.pipeline.detector.configured
                )
                if self.pipeline.module_registry is not None
                else {}
            )
            payload = {
                "current": self.runtime_settings.snapshot(),
                "defaults": self.runtime_settings.defaults,
                "limits": {
                    "max_image_bytes": self.max_image_bytes,
                    "station_number_min": 1,
                    "station_number_max": 5,
                },
                "module_status": module_status,
            }
            if self.pipeline.module_registry is not None:
                payload["visual_sequence"] = {
                    "switch_number": 5,
                }
            if self._inference_status_provider is not None:
                payload["inference"] = dict(self._inference_status_provider())
            return payload

    def update_runtime_settings(
        self,
        patch: Mapping[str, Any],
    ) -> dict[str, Any]:
        if self.runtime_settings is None or self._apply_runtime_settings is None:
            raise ValidationError("runtime settings are not configured")
        with self._runtime_lock:
            previous = self.runtime_settings.snapshot()
            updated = self.runtime_settings.update(patch)
            try:
                self._apply_runtime_settings(updated)
            except Exception:
                self.runtime_settings.replace(previous)
                self._apply_runtime_settings(previous)
                raise
            return self.get_runtime_settings()

    def reset_runtime_settings(self) -> dict[str, Any]:
        if self.runtime_settings is None or self._apply_runtime_settings is None:
            raise ValidationError("runtime settings are not configured")
        with self._runtime_lock:
            previous = self.runtime_settings.snapshot()
            restored = self.runtime_settings.reset()
            try:
                self._apply_runtime_settings(restored)
            except Exception:
                self.runtime_settings.replace(previous)
                self._apply_runtime_settings(previous)
                raise
            return self.get_runtime_settings()

    def _processing_parameters(self) -> dict[str, Any]:
        return (
            self.runtime_settings.snapshot()
            if self.runtime_settings is not None
            else {}
        )
