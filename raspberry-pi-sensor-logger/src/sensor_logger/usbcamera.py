"""USB 相机连续抓拍，按独立时间间隔保存照片。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import os
from pathlib import Path
import time
from typing import Any
from uuid import uuid4

from sensor_logger.inspection import Inspection


@dataclass(frozen=True)
class VisibleCaptureResult:
    """当前帧可直接预览，只有成功存档的帧才有文件路径。"""

    capture_id: str
    timestamp: datetime
    package_path: Path | None
    image_paths: tuple[Path, ...] = ()
    errors: tuple[str, ...] = ()
    jpeg: bytes | None = field(default=None, repr=False, compare=False)


class UsbCamera:
    """通过 OpenCV/V4L2 读取普通 USB UVC 相机。"""

    def __init__(
        self,
        device: int | str = 0,
        width: int = 1920,
        height: int = 1080,
        fps: float = 10.0,
        quality: int = 95,
    ) -> None:
        self.device = device
        self.width = width
        self.height = height
        self.fps = fps
        self.quality = quality
        self._capture: Any | None = None
        self._cv2: Any | None = None

    def _open(self) -> Any:
        if self._capture is not None and self._capture.isOpened():
            return self._capture

        import cv2

        backend = getattr(cv2, "CAP_V4L2", 0)
        capture = cv2.VideoCapture(self.device, backend)
        capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        capture.set(cv2.CAP_PROP_FPS, self.fps)
        if hasattr(cv2, "CAP_PROP_BUFFERSIZE"):
            capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        if not capture.isOpened():
            capture.release()
            raise OSError(f"无法打开 USB 相机：{self.device}")

        # 丢弃刚打开设备时的旧帧，让自动曝光先更新一次。
        ok, frame = capture.read()
        if not ok or frame is None:
            capture.release()
            raise OSError(f"USB 相机首帧读取失败：{self.device}")

        self._cv2 = cv2
        self._capture = capture
        return capture

    def open(self) -> None:
        """提前打开设备，用于启动阶段的硬件完整性检查。"""

        self._open()

    def capture_color_jpeg(self) -> bytes:
        """读取一帧并编码为彩色 JPEG。"""

        capture = self._open()
        cv2 = self._cv2
        if cv2 is None:
            raise RuntimeError("USB 相机尚未完成初始化")

        try:
            ok, frame = capture.read()
            if not ok or frame is None:
                raise OSError("USB 相机彩色帧读取失败")
            encoded, buffer = cv2.imencode(
                ".jpg",
                frame,
                [cv2.IMWRITE_JPEG_QUALITY, self.quality],
            )
            if not encoded:
                raise OSError("USB 相机 JPEG 编码失败")
            return buffer.tobytes()
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        capture, self._capture = self._capture, None
        self._cv2 = None
        if capture is not None:
            capture.release()


class VisiblePackageWriter:
    """按相机分目录保存；旧调用仍支持扁平目录。"""

    def __init__(
        self, root: Path, station_id: str = "", camera_id: str = "raspberry_pi_usb",
        *, channel: str | None = None,
    ) -> None:
        # station_id 和 camera_id 保留在参数中，以兼容现有 cli.py 的调用。
        self.directory = Path(root) / "visible"
        if channel is not None:
            if channel not in ("rgb1", "rgb2"):
                raise ValueError("未知 RGB 通道")
            self.directory /= channel
        self.station_id = station_id
        self.camera_id = camera_id

    def write(
        self,
        color_jpeg: bytes,
        timestamp: datetime,
    ) -> VisibleCaptureResult:
        if not color_jpeg:
            raise ValueError("彩色照片数据不能为空")

        self.directory.mkdir(parents=True, exist_ok=True)
        capture_id = f"color_{timestamp:%Y%m%d_%H%M%S_%f}"
        final_path = self.directory / f"{capture_id}.jpg"

        # 微秒时间戳通常不会重复；仍保留冲突保护，避免覆盖已有照片。
        suffix = 1
        while final_path.exists():
            final_path = self.directory / f"{capture_id}_{suffix:02d}.jpg"
            suffix += 1

        temporary_path = self.directory / f".{final_path.name}.{uuid4().hex}.tmp"
        try:
            with temporary_path.open("xb") as stream:
                stream.write(color_jpeg)
                stream.flush()
                os.fsync(stream.fileno())
            temporary_path.replace(final_path)
        finally:
            temporary_path.unlink(missing_ok=True)

        return VisibleCaptureResult(
            capture_id=final_path.stem,
            timestamp=timestamp,
            package_path=final_path,
            image_paths=(final_path,),
            jpeg=color_jpeg,
        )


class VisibleCameraLogger:
    """协调 USB 相机和照片写入；抓拍失败不终止其他传感器。"""

    def __init__(
        self, camera: UsbCamera, writer: VisiblePackageWriter, *, save_interval: float = 2.0,
        inspection: Inspection | None = None,
    ) -> None:
        if save_interval <= 0:
            raise ValueError("RGB 存档间隔必须大于 0 秒")
        self.camera = camera
        self.writer = writer
        self.save_interval = save_interval
        self._inspection = inspection or Inspection(recording=True)
        self._saved_session = None
        self._next_save = 0.0

    def capture(self, timestamp: datetime) -> VisibleCaptureResult:
        session = self._inspection.session
        now = time.monotonic()
        capture_id = f"color_{timestamp:%Y%m%d_%H%M%S_%f}"
        try:
            color_jpeg = self.camera.capture_color_jpeg()
        except Exception as error:
            return VisibleCaptureResult(
                capture_id=capture_id,
                timestamp=timestamp,
                package_path=None,
                errors=(f"USB 彩色相机抓拍失败：{error}",),
            )

        with self._inspection.commit(session) as recording:
            if not recording or (session is self._saved_session and now < self._next_save):
                return VisibleCaptureResult(capture_id, timestamp, None, jpeg=color_jpeg)
            # 每轮首帧立即存档，即使两轮间隔短于保存周期。
            if session is not self._saved_session:
                self._saved_session = session
                self._next_save = now
            self._next_save += self.save_interval
            if self._next_save <= now:
                self._next_save = now + self.save_interval
            try:
                return self.writer.write(color_jpeg, timestamp)
            except Exception as error:
                return VisibleCaptureResult(
                    capture_id, timestamp, None, jpeg=color_jpeg,
                    errors=(f"RGB 照片保存失败：{error}",),
                )

    def close(self) -> None:
        self.camera.close()
