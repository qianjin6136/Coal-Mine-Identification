"""树莓派 5 云台和高电平有源蜂鸣器。仅本机采集服务通过 Unix 套接字访问。"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
import json
import logging
from pathlib import Path
import signal
import socket
import threading
import time

from sensor_logger.PWM import DualServoScanner
from sensor_logger.thresholds import DEFAULT_THRESHOLDS

LOGGER = logging.getLogger(__name__)
CONTROL_SOCKET = Path("/run/servo-scanner/control.sock")
BUZZER_GPIO = 17
START_DELAY_S = 1.0
BUZZER_HOLD_AFTER_START_S = 1.0
COMMANDS = {"/buzzer/on", "/buzzer/off", "/gimbal/on", "/gimbal/off"}
ALARM_SOURCES = {*DEFAULT_THRESHOLDS, "thermal", "smoke"}


def request_gpio(pin: int, settings, consumer: str):
    """不同内核上 RP1 的 gpiochip 编号不同，按标签查找。"""
    import gpiod

    for device in sorted(Path("/dev").glob("gpiochip*")):
        try:
            chip = gpiod.Chip(str(device))
        except PermissionError:
            continue
        with chip:
            if chip.get_info().label == "pinctrl-rp1":
                return chip.request_lines(consumer=consumer, config={pin: settings})
    raise RuntimeError("未找到可访问的 pinctrl-rp1，请检查 gpiochip 权限")


class Buzzer:
    def __init__(self) -> None:
        import gpiod
        from gpiod.line import Direction, Value

        # 申请输出时就指定低电平。
        self.value = Value
        settings = gpiod.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE)
        self.line = request_gpio(BUZZER_GPIO, settings, "servo-scanner")

    def set(self, on: bool) -> None:
        value = self.value.ACTIVE if on else self.value.INACTIVE
        self.line.set_value(BUZZER_GPIO, value)
        if self.line.get_value(BUZZER_GPIO) != value:
            raise OSError("蜂鸣器 GPIO 输出回读不一致")

    def close(self) -> None:
        try:
            self.set(False)
        finally:
            self.line.release()


class Controller:
    """单线程处理指令和定时启动。仅扫描过程在可中断的工作线程中运行。"""

    def __init__(self, scanner: DualServoScanner, buzzer: Buzzer | None):
        self.scanner = scanner
        self.buzzer = buzzer
        self.sounding = False
        self.start_at: float | None = None
        self.alarms: set[str] = set()
        self.auto_buzzer = False
        self.auto_scan = False
        self.buzzer_until = 0.0
        self.first_cycle_done = threading.Event()
        self.stop_event = threading.Event()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gimbal")
        self.worker: Future | None = None

    def _scan_and_center(self) -> None:
        # 同一个工作线程独占 PWM，停止应答无需等待舵机归中。
        self.scanner.scan(self.stop_event, first_cycle_done=self.first_cycle_done)
        self.scanner.return_center()

    def stop(self) -> None:
        self.start_at = None
        self.auto_scan = False
        self.stop_event.set()

    def _set_buzzer(self, on: bool) -> None:
        if self.buzzer and self.sounding != on:
            self.buzzer.set(on)
            self.sounding = on

    def update(self, command: str = "") -> dict:
        if self.worker is not None and self.worker.done():
            self.worker.result()  # PWM 故障交给服务清理并重启
            self.worker = None
        scanning = self.worker is not None and not self.stop_event.is_set()
        if command.startswith("/alarms/"):
            sources = command.removeprefix("/alarms/")
            active = set(sources.split(",")) if sources else set()
            # 只响应新出现的来源。相同状态重发不重置延时，也不撤销手动静音。
            if active - self.alarms:
                if not self.sounding and self.buzzer:
                    self._set_buzzer(True)
                    self.auto_buzzer = True
                if not scanning and self.start_at is None:
                    self.start_at = time.monotonic() + START_DELAY_S
                    self.auto_scan = True
            self.alarms = active
        elif command == "/buzzer/off":
            self.stop()
            self._set_buzzer(False)
            self.auto_buzzer = False
        elif command == "/buzzer/on" and self.buzzer and not self.sounding:
            self._set_buzzer(True)
            if not scanning and self.start_at is None:
                self.start_at = time.monotonic() + START_DELAY_S
        elif command == "/gimbal/off":
            self.stop()
        elif command == "/gimbal/on" and not scanning and self.start_at is None:
            self.start_at = time.monotonic()

        # 若上一轮尚在归中，等待归中完成再启动，绝不让两段轨迹争用 PWM。
        if self.worker is None and self.start_at is not None and time.monotonic() >= self.start_at:
            self.start_at = None
            self.stop_event.clear()
            self.first_cycle_done.clear()
            self.worker = self.executor.submit(self._scan_and_center)
            if self.auto_scan:
                # 保留原来的短报警鸣响时间，不让蜂鸣器跟着整轮扫描延长。
                self.buzzer_until = time.monotonic() + BUZZER_HOLD_AFTER_START_S
        if not self.alarms:
            # 自动恢复时至少完成首轮双轴轨迹。人工停转、静音和服务退出始终可打断。
            if self.auto_scan and self.start_at is None and self.first_cycle_done.is_set():
                self.stop()
            if self.auto_buzzer and (
                not self.auto_scan or (self.start_at is None and time.monotonic() >= self.buzzer_until)
            ):
                self._set_buzzer(False)
                self.auto_buzzer = False
        return {
            "alarms": sorted(self.alarms),
            "buzzer": self.sounding if self.buzzer else None,
            "gimbal": self.worker is not None and not self.stop_event.is_set(),
            "centering": self.worker is not None and self.stop_event.is_set(),
            "pending": self.start_at is not None,
        }


def request_control(command: str = "/status") -> dict | None:
    """状态缺失时仍允许实时采集和预览。"""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as client:
            client.settimeout(0.5)
            client.connect(str(CONTROL_SOCKET))
            client.sendall(command.encode("ascii"))
            return json.loads(client.recv(512))
    except (OSError, ValueError):
        return None


def serve(controller: Controller, shutdown: threading.Event) -> None:
    CONTROL_SOCKET.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as server:
        server.bind(str(CONTROL_SOCKET))
        server.listen(8)
        while not shutdown.is_set():
            controller.update()
            timeout = 0.1
            if controller.worker is None and controller.start_at is not None:
                timeout = min(timeout, max(0.001, controller.start_at - time.monotonic()))
            server.settimeout(timeout)
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            with conn:
                conn.settimeout(0.1)
                try:
                    command = conn.recv(64).decode("ascii")
                except (OSError, UnicodeError):
                    continue
                # 自动报警仅允许采集进程经本机套接字提交，不加入网页 COMMANDS。
                if command.startswith("/alarms/"):
                    sources = command.removeprefix("/alarms/")
                    if sources and not set(sources.split(",")) <= ALARM_SOURCES:
                        continue
                elif command != "/status" and command not in COMMANDS:
                    continue
                if shutdown.is_set():
                    continue
                state = controller.update(command)
                try:
                    conn.sendall(json.dumps(state).encode())
                except OSError:
                    pass  # 请求方已断开，指令已生效。


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    shutdown = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: shutdown.set())
    scanner = DualServoScanner()
    try:
        buzzer = Buzzer()
    except (ImportError, OSError, RuntimeError) as exc:
        LOGGER.warning("GPIO %d 蜂鸣器不可用，仍可手动控制云台：%s", BUZZER_GPIO, exc)
        buzzer = None
    controller = Controller(scanner, buzzer)
    try:
        scanner.open()
        scanner.hold_center()
        serve(controller, shutdown)
    finally:
        controller.stop()
        try:
            if buzzer:
                buzzer.close()
        finally:
            controller.executor.shutdown(wait=True)
            scanner.close()


if __name__ == "__main__":
    main()
