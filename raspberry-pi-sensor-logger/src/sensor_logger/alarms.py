"""连续采集期间在树莓派本机汇总异常，控制服务负责计时和执行。"""

from __future__ import annotations

import logging
import math
import threading
import time

from sensor_logger.actuators import BUZZER_GPIO, request_control, request_gpio
from sensor_logger.models import GasReading
from sensor_logger.thresholds import DEFAULT_THRESHOLDS, assess_concentration

LOGGER = logging.getLogger(__name__)
THERMAL_THRESHOLD_C = 45.0


class SmokeInput:
    """选配的数字量烟雾输入。未配置时不申请 GPIO。"""

    def __init__(self, pin: int, active_level: str) -> None:
        if not 0 <= pin <= 27 or pin in {0, 1, 2, 3, 12, 13, 14, 15, BUZZER_GPIO}:
            raise ValueError("烟雾 GPIO 超出范围或与已有设备冲突")
        if active_level not in {"0", "1"}:
            raise ValueError("请按模块规格设置 SENSOR_SMOKE_ACTIVE_LEVEL=0 或 1")
        import gpiod
        from gpiod.line import Direction, Value

        self.pin = pin
        self.active = Value.ACTIVE
        settings = gpiod.LineSettings(direction=Direction.INPUT, active_low=active_level == "0")
        self.line = request_gpio(pin, settings, "sensor-smoke")

    def read(self) -> bool:
        return self.line.get_value(self.pin) == self.active

    def close(self) -> None:
        self.line.release()


class AlarmMonitor:
    """按通道保留最近一次有效判定。各采样线程串行提交，避免旧状态覆盖新告警。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: set[str] = set()
        self._retry_at = 0.0
        self._unavailable = False

    def reset(self) -> None:
        with self._lock:
            self._active.clear()
            self._retry_at = 0.0
            self._unavailable = False
            # 先取消待转、扫描和蜂鸣，再清除控制端保留的告警来源。
            stopped = request_control("/buzzer/off")
            cleared = request_control("/alarms/")
            if stopped is None or cleared is None:
                LOGGER.warning("巡检已停止，未能确认云台和蜂鸣器已复位，请检查控制服务")

    def gas(self, readings: tuple[GasReading, ...]) -> None:
        updates = {}
        for reading in readings:
            key = reading.channel.lower()
            rule = DEFAULT_THRESHOLDS.get(key)
            if rule is None or reading.error or reading.value is None or not math.isfinite(reading.value):
                continue
            if reading.unit and reading.unit != rule.unit:
                continue
            # 与 CSV 共用浓度阈值。模组原始预警使用自己的报点，不能代替数值判定。
            status = reading.status.strip().lower()
            if status not in {"normal", "warning", "low_alarm", "high_alarm", "stel_alarm", "twa_alarm"}:
                continue
            updates[key] = assess_concentration(reading) is not None
        self._update(updates)

    def thermal(self, maximum_c: float | None) -> None:
        valid = maximum_c is not None and math.isfinite(maximum_c)
        self._update({"thermal": maximum_c > THERMAL_THRESHOLD_C} if valid else {})

    def smoke(self, detected: bool) -> None:
        self._update({"smoke": detected})

    def _update(self, updates: dict[str, bool]) -> None:
        with self._lock:
            previous = self._active.copy()
            for key, active in updates.items():
                if active:
                    self._active.add(key)
                else:
                    self._active.discard(key)
            sources = ",".join(sorted(self._active))
            if previous != self._active:
                LOGGER.warning("当前自动报警来源：%s", sources or "全部恢复")
            elif not (self._active or self._unavailable) or time.monotonic() < self._retry_at:
                return

            # 仅本机套接字可用。持续异常定期重发，覆盖控制服务晚启动或重启。
            state = request_control("/alarms/" + sources)
            if state is None and not self._unavailable:
                LOGGER.error("自动联动未确认，请检查 servo-scanner.service，将自动重试")
            elif state is not None and self._unavailable:
                LOGGER.info("自动联动控制服务已恢复")
            self._unavailable = state is None
            self._retry_at = time.monotonic() + 1.0
