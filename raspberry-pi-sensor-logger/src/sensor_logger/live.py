"""仅通过树莓派回环地址提供采样和设备控制，供上位机通过 SSH 转发。"""

from __future__ import annotations

from collections import deque
import base64
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from sensor_logger.archive import Archive
from sensor_logger.actuators import COMMANDS, request_control
from sensor_logger.inspection import Inspection
from sensor_logger.models import GasSampleResult, ImagePairResult
from sensor_logger.thresholds import status_message_for_reading
from sensor_logger.usbcamera import VisibleCaptureResult


class LatestSamples:
    """在内存中保留最新的 RGB、热像和气体读数。"""

    def __init__(self, gas_interval: float, camera_interval: float, rgb_fps: float = 10.0):
        self.gas_ttl = max(10.0, 3 * gas_interval)
        self.camera_ttl = max(5.0, 3 * camera_interval)
        self._lock = threading.Lock()
        self._gas = None
        self._images = None
        self._rgb = {}
        self._frames = {name: deque(maxlen=30) for name in ("rgb1", "rgb2")}
        self.rgb_ttl = max(2.0, 3 / rgb_fps)

    def publish_rgb(self, channel: str, result: VisibleCaptureResult) -> None:
        with self._lock:
            now = time.monotonic()
            ticks = self._frames[channel]
            if not result.jpeg:
                ticks.clear()
                self._rgb.pop(channel, None)
                return
            if ticks and now - ticks[-1] > self.rgb_ttl:
                ticks.clear()
            ticks.append(now)
            span = ticks[-1] - ticks[0]
            fps = round((len(ticks) - 1) / span, 1) if span else None
            self._rgb[channel] = (now, result.timestamp.isoformat(), result.jpeg, fps)

    def publish(self, result: GasSampleResult | ImagePairResult) -> None:
        with self._lock:
            if isinstance(result, GasSampleResult):
                self._gas = (time.monotonic(), result)
            else:
                self._images = (time.monotonic(), result)

    def snapshot(self, channel: str) -> dict:
        with self._lock:
            gas, images, rgb = self._gas, self._images, self._rgb.copy()
        now = time.monotonic()
        payload = {"gas": None, "images": None}
        if gas and now - gas[0] <= self.gas_ttl:
            sample = gas[1]
            payload["gas"] = {
                "time": sample.timestamp.isoformat(),
                "readings": {
                    r.channel: {
                        "value": str(r.value) if r.value is not None else None,
                        "unit": r.unit,
                        "status": r.status,
                        "message": status_message_for_reading(r, r.channel.upper()),
                    }
                    for r in sample.readings
                },
            }
        sources = {}
        times = {}
        rates = {}
        for key, (published, stamp, jpeg, fps) in rgb.items():
            if now - published <= self.rgb_ttl:
                sources[key], times[key], rates[key] = jpeg, stamp, fps
        peak = None
        if images and now - images[0] <= self.camera_ttl:
            pair = images[1]
            if pair.thermal_png or pair.thermal_path:
                sources["thermal"] = pair.thermal_png or pair.thermal_path
                times["thermal"] = pair.timestamp.isoformat()
                peak = pair.maximum_c
            if pair.visible_path and "rgb1" not in sources:
                sources["rgb1"] = pair.visible_path
                times["rgb1"] = pair.timestamp.isoformat()

        if sources:
            # 旧版上位机的 /visible 指向第一路 RGB。状态请求只传时间和帧率。
            selected = "rgb1" if channel == "visible" else channel
            image = None
            if selected in sources:
                source = sources[selected]
                try:
                    data = source if isinstance(source, bytes) else source.read_bytes()
                    image = base64.b64encode(data).decode("ascii")
                except OSError:
                    logging.getLogger("sensor_logger").warning("预览图像不可读：%s", source)
                    times.pop(selected)
            payload["images"] = {
                "time": times.get(selected) or max(times.values(), default=None),
                "times": times,
                "fps": rates,
                "maximum_c": peak,
                "visible": "rgb1" in times,
                "rgb1": "rgb1" in times,
                "rgb2": "rgb2" in times,
                "thermal": "thermal" in times,
                "image": image,
            }
        return payload


def start_preview(
    samples: LatestSamples, archive: Archive | None, inspection: Inspection, *, port: int = 8765,
) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def do_GET(self) -> None:
            recording = inspection.session is not None
            if self.path == "/inspection":
                self._json(200, {"recording": recording})
                return
            if archive is not None and self.path.startswith("/archive"):
                if not recording:
                    self.send_error(423, "Inspection paused")
                    return
                archive.serve(self)
                return
            if self.path not in ("/snapshot", "/visible", "/rgb1", "/rgb2", "/thermal"):
                self.send_error(404)
                return
            sample = samples.snapshot(self.path[1:])
            sample["recording"] = recording
            sample["controls"] = request_control()
            self._json(200, sample)

        def do_POST(self) -> None:
            if self.path not in COMMANDS and self.path not in {"/inspection/on", "/inspection/off"}:
                self.send_error(404)
                return
            if self.headers.get("X-Inspection-Control") != "1":
                self.send_error(403)
                return
            if self.path.startswith("/inspection/"):
                recording = inspection.set_recording(self.path == "/inspection/on")
                logging.getLogger("sensor_logger").info("巡检状态：%s", "存档中" if recording else "仅预览")
                self._json(200, {"recording": recording})
                return
            state = request_control(self.path)
            if state is None:
                self._json(503, {"detail": "云台控制服务不可用，请检查 servo-scanner.service"})
            elif self.path.startswith("/buzzer/") and state["buzzer"] is None:
                self._json(503, {"detail": "蜂鸣器 GPIO 不可用，请检查接线、权限和服务日志"})
            else:
                self._json(200, state)

        def _json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass  # 浏览器已离开或隧道断开。

        def log_message(self, format, *args):
            logging.getLogger("sensor_logger").debug(format, *args)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="preview").start()
    return server
