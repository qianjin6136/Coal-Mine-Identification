"""采样协调与固定周期调度。"""

from __future__ import annotations

import time
import math
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Protocol

from sensor_logger.gas import CHANNELS
from sensor_logger.inspection import Inspection
from sensor_logger.models import GasReading, GasSampleResult, ImagePairResult
from sensor_logger.thermal import PIXEL_COUNT, ThermalImageWriter


class GasReader(Protocol):
    def read_all(self) -> tuple[GasReading, ...]: ...


class Camera(Protocol):
    def read_frame(self) -> list[float]: ...


class CsvWriter(Protocol):
    def append(self, timestamp, sample_id, readings, errors=()): ...


class ImageWriter(Protocol):
    def write(self, temperatures, timestamp, sample_id) -> Path: ...


class VisibleResult(Protocol):
    package_path: Path | None
    errors: tuple[str, ...]


class VisibleLogger(Protocol):
    def capture(self, timestamp: datetime) -> VisibleResult: ...


class StopEvent(Protocol):
    def is_set(self) -> bool: ...

    def wait(self, timeout: float) -> bool: ...


class GasLogger:
    """独立读取四合一气体传感器并追加一行 CSV。"""

    def __init__(
        self,
        gas_reader: GasReader,
        csv_writer: CsvWriter,
        on_readings: Callable[[tuple[GasReading, ...]], None] | None = None,
        inspection: Inspection | None = None,
    ) -> None:
        self._inspection = inspection or Inspection(recording=True)
        self._gas_reader = gas_reader
        self._csv_writer = csv_writer
        self._on_readings = on_readings

    def capture(self, sample_id: int, timestamp: datetime) -> GasSampleResult:
        session = self._inspection.session
        service_errors: list[str] = []
        try:
            readings = self._gas_reader.read_all()
        except Exception as error:
            message = f"气体读取失败：{error}"
            service_errors.append(message)
            readings = tuple(
                GasReading(
                    channel=channel,
                    slave_id=slave_id,
                    value=None,
                    status="read_error",
                )
                for channel, slave_id in CHANNELS
            )

        csv_path = None
        with self._inspection.commit(session) as recording:
            if recording:
                if self._on_readings:
                    self._on_readings(readings)
                csv_path = self._csv_writer.append(timestamp, sample_id, readings, errors=service_errors)
        reading_errors = tuple(
            reading.error for reading in readings if reading.error
        )
        return GasSampleResult(
            sample_id=sample_id,
            timestamp=timestamp,
            csv_path=csv_path,
            errors=reading_errors + tuple(service_errors),
            readings=readings,
        )


class ImagePairLogger:
    """保存热像。旧调用可以附带同步抓拍，新版两路 RGB 独立调度。"""

    def __init__(
        self,
        camera: Camera,
        image_writer: ImageWriter,
        visible_logger: VisibleLogger | None = None,
        on_temperature: Callable[[float | None], None] | None = None,
        inspection: Inspection | None = None,
    ) -> None:
        self._inspection = inspection or Inspection(recording=True)
        self._camera = camera
        self._image_writer = image_writer
        self._visible_logger = visible_logger
        self._on_temperature = on_temperature

    def capture(self, sample_id: int, timestamp: datetime) -> ImagePairResult:
        session = self._inspection.session
        errors: list[str] = []
        thermal_png = None
        thermal_path = None
        maximum_c = None
        try:
            frame = self._camera.read_frame()
            if len(frame) == PIXEL_COUNT and all(math.isfinite(value) for value in frame):
                maximum_c = max(frame)
        except Exception as error:
            errors.append(f"热像读取失败：{error}")
        if self._on_temperature:
            with self._inspection.commit(session) as recording:
                if recording:
                    self._on_temperature(maximum_c)
        writer = self._image_writer
        if not errors and isinstance(writer, ThermalImageWriter):
            try:
                thermal_png = writer.encode(frame, timestamp, sample_id)
            except Exception as error:
                errors.append(f"热像编码失败：{error}")

        visible_path = None
        with self._inspection.commit(session) as recording:
            if recording:
                if not errors:
                    try:
                        if isinstance(writer, ThermalImageWriter):
                            thermal_path = writer.save(thermal_png, timestamp, sample_id)
                        else:
                            # 兼容仅提供 write 的旧版离线写入器。
                            thermal_path = writer.write(frame, timestamp, sample_id)
                    except Exception as error:
                        errors.append(f"热像保存失败：{error}")
                if self._visible_logger is not None:
                    visible_result = self._visible_logger.capture(timestamp)
                    errors.extend(visible_result.errors)
                    visible_path = visible_result.package_path
        return ImagePairResult(
            sample_id=sample_id,
            timestamp=timestamp,
            thermal_path=thermal_path,
            thermal_png=thermal_png,
            maximum_c=maximum_c,
            visible_path=visible_path,
            errors=tuple(errors),
        )


def run_periodic(
    capture: Callable[[int, datetime], object],
    interval: float = 5.0,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] = lambda: datetime.now().astimezone(),
    max_samples: int | None = None,
    stop_event: StopEvent | None = None,
) -> None:
    """立即采样一次，之后按单调时钟的绝对截止时间重复。"""

    if interval <= 0:
        raise ValueError("采样间隔必须大于 0 秒")
    if max_samples is not None and max_samples <= 0:
        return

    deadline = clock()
    sample_id = 1
    while max_samples is None or sample_id <= max_samples:
        if stop_event is not None and stop_event.is_set():
            break
        capture(sample_id, now())
        if max_samples is not None and sample_id >= max_samples:
            break
        sample_id += 1
        deadline += interval
        delay = deadline - clock()

        # 长时间读硬件或系统暂停后跳过已经错过的周期，避免密集补采。
        if delay < 0:
            missed = math.ceil((-delay) / interval)
            deadline += missed * interval
            delay = deadline - clock()
        if delay > 0:
            if stop_event is not None:
                if stop_event.wait(delay):
                    break
            else:
                sleep(delay)
