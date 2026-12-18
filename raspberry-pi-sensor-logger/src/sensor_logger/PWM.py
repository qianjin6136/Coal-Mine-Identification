"""双路 YB-SG90 云台硬件 PWM 交替扫描控制模块（树莓派 5 RP1 硬件 PWM）。

接线：
- 底座舵机（水平 Pan） : GPIO 13（物理第 33 针，RP1 PWM0 ch1），中位 12.0°，范围 2.0° ~ 22.0°（±10°）
- 上面舵机（俯仰 Tilt）: GPIO 12（物理第 32 针，RP1 PWM0 ch0），中位 90.0°，抬头 20° / 低头 60°

运动方式：
- 先底座单独左右平滑扫描并回中，再上面单独抬头/低头平滑扫描并回中，两轴不同时运动。

运行：
    python3 src/sensor_logger/PWM.py                    # 固定在初始角度 30 秒
    python3 src/sensor_logger/PWM.py --scan --duration 0 # 手动测试持续扫描
"""

from __future__ import annotations

import argparse
import glob
import logging
import math
import os
import signal
import sys
import threading
import time
from typing import Sequence

LOGGER = logging.getLogger(__name__)

# RP1 硬件 PWM（50 MHz 晶振，直接输出到 GPIO 12 / 13，无软件抖动）
RP1_PWM0_DEVICE = "1f00098000.pwm"
TOP_PWM_CHANNEL = 0     # GPIO 12（物理第 32 针）
BASE_PWM_CHANNEL = 1    # GPIO 13（物理第 33 针）

PWM_PERIOD_NS = 20_000_000  # 50 Hz
MIN_PULSE_NS = 500_000      # 0°
MAX_PULSE_NS = 2_500_000    # 180°
UPDATE_DT_S = 0.02          # 50 Hz 刷新间隔
CENTER_SETTLE_S = 0.4       # 每次开始扫描前，双轴在中位稳定

# 底座参数（±10°，中位 12° 以远离 0° 机械死点）
BASE_CENTER_DEG = 12.0
BASE_AMP_DEG = 10.0
BASE_SPEED_DPS = 12.0       # 底座平均角速度（度/秒）

# 上面俯仰参数（抬头 20° = 110° / 低头 60° = 30°；中位 90°）
TOP_CENTER_DEG = 90.0
TOP_UP_DEG = 20.0
TOP_DOWN_DEG = 60.0
TOP_UP_SIGN = 1.0
TOP_SPEED_DPS = 24.0        # 上面平均角速度（度/秒）

END_HOLD_S = 0.15           # 端点短停时间（秒）
AXIS_PAUSE_S = 0.25         # 换轴间隔停顿（秒）
DEFAULT_DURATION_S = 30.0


def find_rp1_pwmchip() -> str:
    for path in sorted(glob.glob("/sys/class/pwm/pwmchip*")):
        if RP1_PWM0_DEVICE in os.path.realpath(path):
            return path
    raise RuntimeError(
        "未检测到树莓派 5 硬件 PWM (1f00098000.pwm)，请先执行："
        "sudo dtoverlay deploy/rp1-pwm0-12-13.dtbo"
    )


def deg_to_duty_ns(angle_deg: float, min_deg: float, max_deg: float) -> int:
    clamped = max(min_deg, min(max_deg, angle_deg))
    clamped = max(0.0, min(180.0, clamped))
    ns = MIN_PULSE_NS + (clamped / 180.0) * (MAX_PULSE_NS - MIN_PULSE_NS)
    return max(MIN_PULSE_NS, min(MAX_PULSE_NS, int(round(ns))))


def _write_sysfs(path: str, value: str) -> None:
    with open(path, "w", encoding="ascii") as f:
        f.write(value)


class HardwarePWMChannel:
    """单路 Linux sysfs 硬件 PWM 通道。"""

    def __init__(self, chip_path: str, channel: int) -> None:
        self.chip_path = chip_path
        self.channel = channel
        self.dir = os.path.join(chip_path, f"pwm{channel}")

    def open(self) -> None:
        if not os.path.exists(self.dir):
            _write_sysfs(os.path.join(self.chip_path, "export"), str(self.channel))
            for _ in range(50):
                if os.path.exists(os.path.join(self.dir, "period")):
                    break
                time.sleep(0.02)
        _write_sysfs(os.path.join(self.dir, "period"), str(PWM_PERIOD_NS))

    def set_duty_ns(self, duty_ns: int) -> None:
        _write_sysfs(os.path.join(self.dir, "duty_cycle"), str(duty_ns))

    def enable(self, on: bool) -> None:
        _write_sysfs(os.path.join(self.dir, "enable"), "1" if on else "0")


class DualServoScanner:
    """底座与上面交替执行的硬件 PWM 平滑扫描器。"""

    def __init__(
        self,
        base_amp: float = BASE_AMP_DEG,
        top_up_deg: float = TOP_UP_DEG,
        top_down_deg: float = TOP_DOWN_DEG,
        top_up_sign: float = TOP_UP_SIGN,
    ) -> None:
        self.base_min = BASE_CENTER_DEG - base_amp
        self.base_max = BASE_CENTER_DEG + base_amp
        if not (0.0 <= self.base_min < self.base_max <= 180.0):
            raise ValueError(f"底座角度范围越界: [{self.base_min}°, {self.base_max}°]")

        self.top_up_target = TOP_CENTER_DEG + top_up_sign * top_up_deg
        self.top_down_target = TOP_CENTER_DEG - top_up_sign * top_down_deg
        self.top_min = min(self.top_up_target, self.top_down_target)
        self.top_max = max(self.top_up_target, self.top_down_target)
        if not (0.0 <= self.top_min < self.top_max <= 180.0):
            raise ValueError(f"上面角度范围越界: [{self.top_min}°, {self.top_max}°]")

        self._base_pwm: HardwarePWMChannel | None = None
        self._top_pwm: HardwarePWMChannel | None = None
        self._base_deg = BASE_CENTER_DEG
        self._top_deg = TOP_CENTER_DEG

    def open(self) -> None:
        chip = find_rp1_pwmchip()
        base_pwm = HardwarePWMChannel(chip, BASE_PWM_CHANNEL)
        top_pwm = HardwarePWMChannel(chip, TOP_PWM_CHANNEL)
        base_pwm.open()
        top_pwm.open()
        self._base_pwm = base_pwm
        self._top_pwm = top_pwm
        LOGGER.info(
            "硬件 PWM 就绪 (%s) | 底座 GPIO 13 [%.1f°~%.1f°, 中位 %.1f°] | 上面 GPIO 12 [%.1f°~%.1f°, 中位 %.1f°]",
            chip,
            self.base_min, self.base_max, BASE_CENTER_DEG,
            self.top_min, self.top_max, TOP_CENTER_DEG,
        )

    def _set_base(self, deg: float) -> None:
        assert self._base_pwm is not None
        self._base_pwm.set_duty_ns(deg_to_duty_ns(deg, self.base_min, self.base_max))
        self._base_deg = deg

    def _set_top(self, deg: float) -> None:
        assert self._top_pwm is not None
        self._top_pwm.set_duty_ns(deg_to_duty_ns(deg, self.top_min, self.top_max))
        self._top_deg = deg

    def _move_axis(
        self,
        axis: str,
        target_deg: float,
        speed_dps: float,
        stop_event: threading.Event,
        deadline: float | None,
    ) -> bool:
        start_deg = self._base_deg if axis == "base" else self._top_deg
        diff = target_deg - start_deg
        if abs(diff) < 1e-3:
            if diff and not stop_event.is_set():
                (self._set_base if axis == "base" else self._set_top)(target_deg)
            return not stop_event.is_set()

        move_s = max(0.25, abs(diff) / speed_dps)
        t0 = time.monotonic()
        while not stop_event.is_set():
            now = time.monotonic()
            if deadline is not None and now >= deadline:
                return False
            u = min(1.0, (now - t0) / move_s)
            # 余弦缓入缓出，换向速度平滑过渡到 0
            ease = 0.5 * (1.0 - math.cos(math.pi * u))
            deg = target_deg if u >= 1.0 else start_deg + diff * ease
            if axis == "base":
                self._set_base(deg)
            else:
                self._set_top(deg)
            if u >= 1.0:
                return True
            stop_event.wait(UPDATE_DT_S)
        return False

    def _pause(self, seconds: float, stop_event: threading.Event, deadline: float | None) -> bool:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            seconds = min(seconds, remaining)
        if stop_event.wait(seconds):
            return False
        return deadline is None or time.monotonic() < deadline

    def hold_center(self) -> None:
        """初始化时定位并保持，运行期间始终启用两路 PWM。"""
        assert self._base_pwm is not None and self._top_pwm is not None
        self._set_base(BASE_CENTER_DEG)
        self._set_top(TOP_CENTER_DEG)
        self._base_pwm.enable(True)
        self._top_pwm.enable(True)

    def scan(
        self,
        stop_event: threading.Event,
        duration_s: float = 0,
        *,
        first_cycle_done: threading.Event | None = None,
    ) -> None:
        """所有扫描入口沿用原始启动顺序，计时从定位完成后开始。"""
        if stop_event.is_set():
            return
        self.hold_center()
        if stop_event.wait(CENTER_SETTLE_S):
            return
        LOGGER.info(
            "开始交替扫描（先底座后上面，%s）...",
            f"运行 {duration_s:.1f}s 后自动停止" if duration_s > 0 else "持续运行",
        )
        deadline = (time.monotonic() + duration_s) if duration_s > 0 else None

        first_cycle = True
        while not stop_event.is_set():
            if deadline is not None and time.monotonic() >= deadline:
                break

            # 1. 底座单独左右扫描并回中
            for target in (self.base_min, self.base_max, BASE_CENTER_DEG):
                if not self._move_axis("base", target, BASE_SPEED_DPS, stop_event, deadline):
                    return
                if first_cycle:
                    LOGGER.info("底座 GPIO 13 已写入目标 %.1f°", target)
                if not self._pause(END_HOLD_S, stop_event, deadline):
                    return
            if not self._pause(AXIS_PAUSE_S, stop_event, deadline):
                return

            # 2. 上面单独抬头/低头扫描并回中
            for target in (self.top_up_target, self.top_down_target, TOP_CENTER_DEG):
                if not self._move_axis("top", target, TOP_SPEED_DPS, stop_event, deadline):
                    return
                if first_cycle:
                    LOGGER.info("俯仰 GPIO 12 已写入目标 %.1f°", target)
                if not self._pause(END_HOLD_S, stop_event, deadline):
                    return
            if first_cycle:
                first_cycle = False
                if first_cycle_done is not None:
                    first_cycle_done.set()
            if not self._pause(AXIS_PAUSE_S, stop_event, deadline):
                return

    def return_center(self) -> None:
        """停止扫描后平滑归中，不关闭 PWM。"""
        uninterrupted = threading.Event()
        self._move_axis("base", BASE_CENTER_DEG, 25.0, uninterrupted, None)
        self._move_axis("top", TOP_CENTER_DEG, 35.0, uninterrupted, None)

    def close(self) -> None:
        if self._base_pwm is None or self._top_pwm is None:
            return
        try:
            self.return_center()
            time.sleep(0.25)
        except Exception as exc:
            LOGGER.warning("退出归中异常: %s", exc)
        finally:
            for ch in (self._base_pwm, self._top_pwm):
                try:
                    ch.enable(False)
                except Exception:
                    pass
            self._base_pwm = None
            self._top_pwm = None
            LOGGER.info("已归中并关闭硬件 PWM (GPIO 13 / GPIO 12)")


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )
    parser = argparse.ArgumentParser(description="YB-SG90 双舵机硬件 PWM 交替扫描程序（底座 GPIO 13 + 上面 GPIO 12）")
    parser.add_argument("--base-amp", type=float, default=BASE_AMP_DEG, help=f"底座扫描幅度 ±度（默认 {BASE_AMP_DEG}°）")
    parser.add_argument("--top-up", type=float, default=TOP_UP_DEG, help=f"上面抬头角度（默认 {TOP_UP_DEG}°）")
    parser.add_argument("--top-down", type=float, default=TOP_DOWN_DEG, help=f"上面低头角度（默认 {TOP_DOWN_DEG}°）")
    parser.add_argument("--duration", type=float, default=DEFAULT_DURATION_S, help=f"运行时长秒数，默认 {DEFAULT_DURATION_S:.0f}s（0 表示持续运行）")
    parser.add_argument("--scan", action="store_true", help="显式启动扫描测试，默认仅固定在初始角度")
    args = parser.parse_args(argv)

    stop_event = threading.Event()

    def _on_signal(signum: int, _frame: object) -> None:
        LOGGER.info("收到停止信号 (%d)，准备归中退出...", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)

    scanner = DualServoScanner(
        base_amp=args.base_amp,
        top_up_deg=args.top_up,
        top_down_deg=args.top_down,
    )
    try:
        scanner.open()
        if args.scan:
            scanner.scan(stop_event, args.duration)
        else:
            scanner.hold_center()
            stop_event.wait(args.duration if args.duration > 0 else None)
    except Exception as exc:
        LOGGER.error("舵机扫描出错: %s", exc)
        return 1
    finally:
        scanner.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
