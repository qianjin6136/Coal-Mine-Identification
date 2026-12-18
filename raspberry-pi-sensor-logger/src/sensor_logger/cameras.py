"""把两路 RGB 固定到不同的 V4L2 采集节点，优先使用 USB 端口路径。"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from threading import Event
from typing import Callable


def device_path(device: str | int) -> Path:
    return Path(f"/dev/video{device}" if isinstance(device, int) else device).resolve()


def usb_devices() -> list[str]:
    # 同一 UVC 设备可以有元数据节点和多个别名。只选主视频节点。
    ports = sorted(Path("/dev/v4l/by-path").glob("*usb*-video-index0"))
    devices = {}
    for port in ports:
        if port.exists():
            devices.setdefault(port.resolve(), str(port))
    if not devices:
        for node in sorted(Path("/sys/class/video4linux").glob("video*")):
            try:
                if "usb" in str(node.resolve()) and (node / "index").read_text().strip() == "0":
                    path = Path("/dev") / node.name
                    devices[path] = str(path)
            except OSError:
                continue
    return list(devices.values())


def select_devices(first: str | int, second: str | int) -> dict[str, str | int]:
    selected = {"rgb1": first, "rgb2": second}
    used = {device_path(dev) for dev in selected.values() if dev != "auto"}
    if first != "auto" and second != "auto" and len(used) != 2:
        raise ValueError("RGB 相机 1 和 2 指向同一个设备，请分别指定两个视频节点")
    candidates = usb_devices()
    for key, value in list(selected.items()):
        if value == "auto":
            device = next((d for d in candidates if device_path(d) not in used), None)
            if device is None:
                # 缺失通道保持离线，防止误开非 USB 设备。
                del selected[key]
                continue
            selected[key] = device
            used.add(device_path(device))
    return selected


def run_camera(capture: Callable, fps: float, stop: Event) -> None:
    """独立限速。慢帧结束后立即读取下一帧，不累积待补拍的帧。"""
    interval = 1.0 / fps
    deadline = time.monotonic()
    while not stop.is_set():
        result = capture(datetime.now().astimezone())
        now = time.monotonic()
        deadline = max(deadline + interval, now)
        if result.errors and not result.jpeg:
            deadline = now + 1.0
        stop.wait(deadline - now)
