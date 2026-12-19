"""U 盘离线数据的安全扫描、传感器归档与后台视觉处理。"""

from __future__ import annotations

from dataclasses import replace
import logging
from pathlib import Path
import sqlite3
from threading import Event, RLock, Thread
from typing import Any, Callable, Mapping, Sequence, TYPE_CHECKING, TypeVar

from .offline_preflight import (
    PackageData as PackageData, batch_identifier, _BATCH_ID_RE, _INPUT_DIRECTORIES, _VISIBLE_MANIFEST_SUFFIXES,
)
from .offline_sensors import SensorArchive
from .errors import InspectionError, ValidationError
from .gas_analysis import analyze_gas_samples
from .storage import (
    CaptureRepository,
    DEFAULT_SQLITE_LOCK_RETRY_ATTEMPTS,
    DEFAULT_SQLITE_LOCK_RETRY_DELAYS,
    run_with_sqlite_lock_retry,
)
from .thermal_analysis import analyze_thermal_samples

if TYPE_CHECKING:
    from .service import InspectionService
    from .sync.manager import SyncManager

LOGGER = logging.getLogger(__name__)
_T = TypeVar("_T")


class OfflineBatchManager(SensorArchive):
    """把配置收件箱中的 ``gas/thermal/visible`` 作为一批离线数据。"""

    def __init__(
        self,
        inbox_root: Path,
        repository: CaptureRepository,
        inspection_service: "InspectionService",
        *,
        db_retry_attempts: int = DEFAULT_SQLITE_LOCK_RETRY_ATTEMPTS,
        db_retry_delays: Sequence[float] = DEFAULT_SQLITE_LOCK_RETRY_DELAYS,
        worker_error_backoff_initial: float = 0.5,
        worker_error_backoff_max: float = 10.0,
        max_batch_db_attempts: int = 2,
    ) -> None:
        self.sync: SyncManager | None = None
        self.inbox_root = Path(inbox_root).resolve()
        self.inbox_root.mkdir(parents=True, exist_ok=True)
        self.repository = repository
        self.inspection_service = inspection_service
        self._db_retry_attempts = max(1, int(db_retry_attempts))
        self._db_retry_delays = tuple(float(delay) for delay in db_retry_delays)
        self._worker_error_backoff_initial = max(0.01, float(worker_error_backoff_initial))
        self._worker_error_backoff_max = max(
            self._worker_error_backoff_initial, float(worker_error_backoff_max)
        )
        self._max_batch_db_attempts = max(1, int(max_batch_db_attempts))
        self._stop_event = Event()
        self._wake_event = Event()
        self._thread: Thread | None = None
        self._thread_lock = RLock()
        self._sensor_import_lock = RLock()
        self._active_sensor_imports: set[str] = set()
        self._sensor_import_events: dict[str, Event] = {}
        self._interrupted_sensor_imports: set[str] = set()
        # 仅由单个后台消费者维护。新确认时间自然创建新的重试预算。
        self._batch_db_failures: dict[tuple[str, str | None], int] = {}
        self._last_run_had_db_error = False
        self._last_logged_db_error: str | None = None

    def _run_db_operation(
        self, operation_name: str, operation: Callable[[], _T]
    ) -> _T:
        return run_with_sqlite_lock_retry(
            operation,
            max_attempts=self._db_retry_attempts,
            retry_delays=self._db_retry_delays,
            stop_event=self._stop_event,
            logger=LOGGER,
            operation_name=operation_name,
        )

    def start(self) -> None:
        """启动唯一后台工作线程，并恢复上次意外中断的任务。"""

        with self._thread_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            with self._sensor_import_lock:
                active_sensors = tuple(self._active_sensor_imports)
                self.repository.reset_interrupted_offline_batches(
                    exclude_sensor_batch_ids=active_sensors
                )
            self._stop_event.clear()
            self._thread = Thread(
                target=self._worker_loop,
                name="offline-batch-worker",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        if self.sync:
            self._stop_event.set()
            self.sync.stop()
        with self._thread_lock:
            thread = self._thread
            if thread is None:
                return
            self._stop_event.set()
            self._wake_event.set()
        thread.join(timeout=5.0)
        with self._thread_lock:
            if self._thread is thread and not thread.is_alive():
                self._thread = None

    def discover_batches(self) -> dict[str, Any]:
        """合并收件箱中的轻量发现结果和数据库中的持久化处理状态。"""

        registered = {
            item["batch_id"]: item for item in self.repository.list_offline_batches()
        }
        result: list[dict[str, Any]] = []
        sources = self.sync.snapshots.sources() if self.sync else {}
        manual = self._current_batch_id()
        if manual:
            sources.setdefault(manual, self.inbox_root)
        for batch_id, source in sources.items():
            if batch_id in registered:
                continue
            counts = self.sync.snapshots.counts(batch_id) if self.sync else None
            if counts is None:
                counts = (len(self._visible_items(source / "visible")),
                          self._count_gas_rows(source / "gas"),
                          sum(1 for _ in (source / "thermal").rglob("*.png")))
            result.append({
                "batch_id": batch_id, "source_path": str(source),
                "source_available": True, "status": "discovered",
                "sensor_status": "not_imported", "capture_total": counts[0],
                "capture_succeeded": 0, "capture_failed": 0, "capture_pending": 0,
                "gas_row_count": counts[1], "thermal_frame_count": counts[2],
                "warning_count": 0, "diagnostics": [], "progress_percent": 0.0,
                "detection_confirmed_at": None, "report_confirmed_at": None,
                "can_start_detection": False, "can_confirm_report": False,
                "report_available": False,
            })
        for batch_id, item in registered.items():
            result.append(dict(item, source_available=batch_id in sources))
        result.sort(key=lambda item: str(item["batch_id"]), reverse=True)
        result = [self._attach_sensor_analysis(item) for item in result]
        return {"inbox_path": str(self.inbox_root), "items": result}

    def queue_import(self, batch_id: str) -> dict[str, Any]:
        """预检并登记批次，但等待用户确认后才进入识别队列。"""

        source = self._resolve_batch_source(batch_id)
        if self.repository.offline_batch_exists(batch_id):
            batch = self.repository.get_offline_batch(batch_id)
        else:
            plan = self._preflight(source)
            try:
                batch = self.repository.create_offline_batch(
                    batch_id,
                    source,
                    plan["items"],
                    gas_row_count=plan["gas_row_count"],
                    thermal_frame_count=plan["thermal_frame_count"],
                    diagnostics=plan["diagnostics"],
                )
            except ValidationError:
                if not self.repository.offline_batch_exists(batch_id):
                    raise
                batch = self.repository.get_offline_batch(batch_id)
        if batch.get("sensor_status") != "completed":
            self._ensure_sensors_archived(
                batch_id, source, raise_inspection_error=True
            )
        return self._attach_sensor_analysis(
            self.repository.get_offline_batch(batch_id)
        )

    def _ensure_sensors_archived(
        self,
        batch_id: str,
        source: Path,
        *,
        raise_inspection_error: bool,
    ) -> None:
        """原子领取并执行传感器归档；数据库异常时恢复待导入状态而不误判解析失败。"""

        # 领取及事件登记在同一临界区，等待和文件 I/O 在锁外进行。
        try:
            with self._sensor_import_lock:
                wait_event = self._sensor_import_events.get(batch_id)
                if wait_event is None and batch_id in self._interrupted_sensor_imports:
                    self._run_db_operation(
                        f"reset_sensor_import_running({batch_id})",
                        lambda: self.repository.reset_sensor_import_running(batch_id),
                    )
                    self._interrupted_sensor_imports.discard(batch_id)
                claimed = wait_event is None and self._run_db_operation(
                    f"claim_sensor_import({batch_id})",
                    lambda: self.repository.claim_sensor_import(batch_id),
                )
                if claimed:
                    done_event = Event()
                    self._active_sensor_imports.add(batch_id)
                    self._sensor_import_events[batch_id] = done_event
        except sqlite3.Error as exc:
            if raise_inspection_error:
                raise InspectionError(f"准备传感器导入时发生数据库异常，请稍后重试：{exc}") from exc
            raise

        if not claimed:
            if wait_event is not None:
                for _ in range(150):
                    if wait_event.wait(timeout=0.2):
                        break
                    if self._stop_event.is_set():
                        raise InspectionError("服务正在停止，传感器归档尚未完成")
            try:
                current = self._run_db_operation(
                    f"get_offline_batch({batch_id})",
                    lambda: self.repository.get_offline_batch(
                        batch_id, include_items=False
                    ),
                )
            except sqlite3.Error as exc:
                if raise_inspection_error:
                    raise InspectionError(
                        f"核对传感器导入状态时遇到数据库异常，请稍后重试：{exc}"
                    ) from exc
                raise
            sensor_status = str(current.get("sensor_status") or "")
            if sensor_status == "completed":
                return
            if sensor_status in {"pending", "running"}:
                raise InspectionError(
                    f"批次 {batch_id} 的传感器数据尚未完成入库（当前状态：{sensor_status}），请稍后重试导入"
                )
            return

        try:
            self._archive_sensors(batch_id, source)
            with self._sensor_import_lock:
                self._interrupted_sensor_imports.discard(batch_id)
        except sqlite3.Error as exc:
            try:
                self.repository.reset_sensor_import_running(batch_id)
                with self._sensor_import_lock:
                    self._interrupted_sensor_imports.discard(batch_id)
            except sqlite3.Error as reset_exc:
                with self._sensor_import_lock:
                    self._interrupted_sensor_imports.add(batch_id)
                LOGGER.error(
                    "批次 %s 传感器写库失败后恢复 sensor_status 再次遇数据库错误（原始错误：%s；恢复错误：%s）",
                    batch_id,
                    exc,
                    reset_exc,
                )
            if raise_inspection_error:
                raise InspectionError(
                    f"传感器数据写入数据库失败，请待数据库恢复后重新导入：{exc}"
                ) from exc
            raise
        except Exception as exc:
            self._run_db_operation(
                f"mark_sensor_import_failed({batch_id})",
                lambda msg=str(exc): self.repository.mark_sensor_import_failed(
                    batch_id, msg
                ),
            )
        finally:
            with self._sensor_import_lock:
                self._active_sensor_imports.discard(batch_id)
                self._sensor_import_events.pop(batch_id, None)
            done_event.set()

    def confirm_detection(self, batch_id: str) -> dict[str, Any]:
        batch = self.repository.confirm_offline_batch_detection(batch_id)
        if batch["status"] == "queued":
            self.start()
            self._wake_event.set()
        return batch

    def confirm_report(self, batch_id: str) -> dict[str, Any]:
        return self.repository.confirm_offline_batch_report(batch_id)

    def get_batch(self, batch_id: str) -> dict[str, Any]:
        return self._attach_sensor_analysis(
            self.repository.get_offline_batch(batch_id)
        )

    def _attach_sensor_analysis(self, batch: Mapping[str, Any]) -> dict[str, Any]:
        result = dict(batch)
        if result.get("sensor_status") == "completed":
            samples = self.repository.sensor_samples_for_batch(str(result["batch_id"]))
            result["gas_analysis"] = analyze_gas_samples(samples)
            result["heat_sources"] = [
                {"sample_key": event.sample_key, "maximum_c": event.maximum_c,
                 "captured_at": event.captured_at}
                for event in analyze_thermal_samples(samples).events
            ]
        return result

    def retry_batch(self, batch_id: str) -> dict[str, Any]:
        self._resolve_batch_source(batch_id)
        return self.repository.retry_offline_batch(batch_id)

    def run_pending_once(self) -> bool:
        """领取并完整处理一个批次；测试也可直接调用此确定性入口。"""

        self._last_run_had_db_error = False
        batch = self._run_db_operation(
            "claim_next_offline_batch",
            self.repository.claim_next_offline_batch,
        )
        if batch is None:
            return False
        batch_id = str(batch["batch_id"])
        attempt_key = (
            batch_id,
            str(batch["detection_confirmed_at"])
            if batch.get("detection_confirmed_at") is not None
            else None,
        )
        try:
            source = self._resolve_batch_source(batch_id)
            if batch["sensor_status"] != "completed":
                self._ensure_sensors_archived(
                    batch_id, source, raise_inspection_error=False
                )

            self.inspection_service.reset_visual_sequence(batch_id)
            batch_detail = self._run_db_operation(
                f"get_offline_batch({batch_id})",
                lambda: self.repository.get_offline_batch(batch_id),
            )
            for item in batch_detail["items"]:
                if self._stop_event.is_set():
                    self._run_db_operation(
                        f"requeue_running_offline_batch({batch_id})",
                        lambda: self.repository.requeue_running_offline_batch(batch_id),
                    )
                    return True
                if item["status"] != "pending":
                    if item["status"] == "succeeded" and item.get("capture_id"):
                        capture_id = str(item["capture_id"])
                        if self._run_db_operation(
                            f"capture_exists({capture_id})",
                            lambda cid=capture_id: self.repository.capture_exists(cid),
                        ):
                            existing_capture = self._run_db_operation(
                                f"get_capture({capture_id})",
                                lambda cid=capture_id: self.repository.get_capture(cid),
                            )
                            self.inspection_service.restore_capture_sequence(
                                batch_id, capture_id, existing_capture
                            )
                    continue
                relative_path = str(item["relative_path"])
                self._run_db_operation(
                    f"update_offline_item_running({batch_id}, {relative_path})",
                    lambda rel=relative_path: self.repository.update_offline_item(
                        batch_id, rel, status="running"
                    ),
                )
                # 1) 图片读取、格式与元数据校验属于业务异常，失败时记录为单项 failed。
                try:
                    package = self._load_package(source, relative_path)
                    package = replace(
                        package,
                        metadata=replace(package.metadata, batch_id=batch_id),
                    )
                    planned_id = item.get("capture_id")
                    if planned_id and planned_id != package.metadata.capture_id:
                        raise ValidationError(
                            "capture_id changed after batch preflight"
                        )
                    payloads = [
                        (name, path.read_bytes())
                        for name, path in zip(
                            package.metadata.image_names, package.image_paths
                        )
                    ]
                except Exception as exc:
                    self._run_db_operation(
                        f"update_offline_item_failed({batch_id}, {relative_path})",
                        lambda rel=relative_path, msg=str(exc)[:2000]: self.repository.update_offline_item(
                            batch_id, rel, status="failed", error=msg
                        ),
                    )
                    continue

                # 2) 区分数据库异常与业务/模型异常：sqlite3.Error 禁止归类为图片识别失败。
                capture_id = package.metadata.capture_id
                try:
                    exists = self._run_db_operation(
                        f"capture_exists({capture_id})",
                        lambda cid=capture_id: self.repository.capture_exists(cid),
                    )
                    if exists:
                        self._run_db_operation(
                            f"assert_replay_matches({capture_id})",
                            lambda meta=package.metadata, data=payloads: self.repository.assert_replay_matches(
                                meta, data
                            ),
                        )
                        existing = self._run_db_operation(
                            f"get_capture({capture_id})",
                            lambda cid=capture_id: self.repository.get_capture(cid),
                        )
                        if existing["status"] != "processed":
                            self.inspection_service.reprocess_capture(capture_id)
                        else:
                            self.inspection_service.restore_capture_sequence(
                                batch_id, capture_id, existing
                            )
                    else:
                        self.inspection_service.ingest_capture(
                            package.metadata, payloads
                        )
                except sqlite3.Error:
                    raise
                except Exception as exc:
                    self._run_db_operation(
                        f"update_offline_item_failed({batch_id}, {relative_path})",
                        lambda rel=relative_path, msg=str(exc)[:2000]: self.repository.update_offline_item(
                            batch_id, rel, status="failed", error=msg
                        ),
                    )
                    continue

                # 3) 仅在识别结果已持久化后更新单项与批次统计；数据库异常不改写图片状态。
                self._run_db_operation(
                    f"update_offline_item_succeeded({batch_id}, {relative_path})",
                    lambda rel=relative_path, cid=capture_id: self.repository.update_offline_item(
                        batch_id,
                        rel,
                        status="succeeded",
                        capture_id=cid,
                    ),
                )

            self._run_db_operation(
                f"finish_offline_batch({batch_id})",
                lambda: self.repository.finish_offline_batch(batch_id),
            )
            self._batch_db_failures.pop(attempt_key, None)
            self._last_logged_db_error = None
        except sqlite3.Error as exc:
            self._last_run_had_db_error = True
            self._handle_batch_database_error(batch, attempt_key, exc)
        except Exception as exc:
            try:
                self._run_db_operation(
                    f"finish_offline_batch_error({batch_id})",
                    lambda msg=str(exc): self.repository.finish_offline_batch(
                        batch_id, error=msg
                    ),
                )
            except sqlite3.Error as finish_exc:
                self._last_run_had_db_error = True
                self._fail_claim(batch, f"{exc}，写入结束状态失败：{finish_exc}")
        return True

    def _handle_batch_database_error(
        self,
        batch: dict[str, Any],
        attempt_key: tuple[str, str | None],
        exc: sqlite3.Error,
    ) -> None:
        """在操作级重试失败后执行有上限的批次级恢复；达到上限后停止自动重试并等待人工恢复。"""

        batch_id = batch["batch_id"]
        if (
            attempt_key not in self._batch_db_failures
            and len(self._batch_db_failures) >= 256
        ):
            # 不驱逐其他仍在队列中的任务，否则会绕过重试上限。
            self._fail_claim(batch, f"待恢复队列已满，请手动重试：{exc}")
            return
        failures = self._batch_db_failures.get(attempt_key, 0) + 1
        self._batch_db_failures[attempt_key] = failures

        error_key = f"{batch_id}:{type(exc).__name__}:{exc}"
        if error_key != self._last_logged_db_error:
            LOGGER.error(
                "离线批次 %s 处理期间发生数据库异常（第 %d/%d 轮），已保留已保存识别结果并停止继续处理：%s",
                batch_id,
                failures,
                self._max_batch_db_attempts,
                exc,
            )
            self._last_logged_db_error = error_key
        else:
            LOGGER.debug(
                "离线批次 %s 数据库异常持续（第 %d/%d 轮）：%s",
                batch_id,
                failures,
                self._max_batch_db_attempts,
                exc,
            )

        if failures < self._max_batch_db_attempts:
            try:
                self.repository.requeue_running_offline_batch(batch_id)
            except sqlite3.Error as requeue_exc:
                LOGGER.error(
                    "离线批次 %s 放回队列失败，保留 running 状态待中断恢复机制处理（原始错误：%s；恢复错误：%s）",
                    batch_id,
                    exc,
                    requeue_exc,
                )
            return

        # 达到批次级重试上限：不再重新入队造成重复推理，也不改写图片状态，交由人工重试恢复。
        self._batch_db_failures.pop(attempt_key, None)
        batch_error = (
            f"数据库持续异常（已达批次自动重试上限 {self._max_batch_db_attempts} 次），"
            f"请待数据库恢复后手动重试：{exc}"
        )
        self._fail_claim(batch, batch_error)

    def _fail_claim(self, batch: dict[str, Any], message: str) -> None:
        try:
            self.repository.fail_claimed_batch(batch, message)
        except sqlite3.Error:
            LOGGER.exception("批次 %s 无法记录故障，需恢复数据库后重启服务", batch["batch_id"])

    def _worker_loop(self) -> None:
        current_backoff = self._worker_error_backoff_initial
        while not self._stop_event.is_set():
            self._last_run_had_db_error = False
            try:
                worked = self.run_pending_once()
            except sqlite3.Error as exc:
                worked = False
                self._last_run_had_db_error = True
                error_key = f"worker:{type(exc).__name__}:{exc}"
                if error_key != self._last_logged_db_error:
                    LOGGER.error("离线批次后台工作线程遇到数据库异常，将退避等待：%s", exc)
                    self._last_logged_db_error = error_key
                else:
                    LOGGER.debug("离线批次后台工作线程数据库异常持续：%s", exc)
            except Exception:
                worked = False
                LOGGER.exception("离线批次后台工作线程发生未预期异常")
                if self._stop_event.wait(timeout=self._worker_error_backoff_initial):
                    break
                continue

            if self._last_run_had_db_error:
                delay = min(self._worker_error_backoff_max, current_backoff)
                current_backoff = min(self._worker_error_backoff_max, delay * 2.0)
                if self._stop_event.wait(timeout=delay):
                    break
                continue

            current_backoff = self._worker_error_backoff_initial
            self._last_logged_db_error = None
            if worked:
                continue
            self._wake_event.wait(timeout=1.0)
            self._wake_event.clear()

    def _resolve_batch_source(self, batch_id: str) -> Path:
        if not _BATCH_ID_RE.fullmatch(str(batch_id)):
            raise ValidationError("invalid offline batch id")
        if self.sync and batch_id in self.sync.snapshots.sources():
            # 已登记的手动任务不因出现同名自动草稿而改变原始数据源。
            if self.repository.offline_batch_exists(batch_id):
                current = self.repository.get_offline_batch(batch_id, include_items=False)
                if Path(current["source_path"]) == self.inbox_root and batch_id == self._current_batch_id():
                    return self.inbox_root
            manual = self.inbox_root if batch_id == self._current_batch_id() else None
            return self.sync.snapshots.resolve(batch_id, self._preflight, manual)
        if batch_id != self._current_batch_id():
            raise ValidationError(
                f"offline batch source is no longer available: {batch_id}"
            )
        if not self.inbox_root.is_dir():
            raise ValidationError("offline data directory not found")
        return self.inbox_root

    def _current_batch_id(self) -> str | None:
        """用受支持文件的相对路径生成不依赖文件内容的稳定批次标识。"""

        manifest: list[str] = []
        for directory in _INPUT_DIRECTORIES:
            root = self.inbox_root / directory
            if not root.is_dir():
                continue
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                relative = path.relative_to(self.inbox_root)
                if self._has_hidden_part(relative):
                    continue
                suffix = path.suffix.lower()
                supported = (
                    (directory == "gas" and suffix == ".csv")
                    or (directory == "thermal" and suffix == ".png")
                    or (
                        directory == "visible"
                        and suffix in _VISIBLE_MANIFEST_SUFFIXES
                    )
                )
                if supported:
                    manifest.append(relative.as_posix())
        if not manifest:
            return None
        return batch_identifier(manifest)
