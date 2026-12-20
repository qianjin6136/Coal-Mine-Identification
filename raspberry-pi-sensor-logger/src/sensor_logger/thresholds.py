"""气体浓度软件阈值与模组状态。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from sensor_logger.models import GasReading


@dataclass(frozen=True)
class GasThreshold:
    """单个气体通道的低/高报点。"""

    label: str
    unit: str
    low: Decimal | None = None
    high: Decimal | None = None
    low_text: str = "低报"
    high_text: str = "高报"


# 低氧预警独立于比赛项目的蜂鸣器和云台联动，不更改模组报点。
O2_WARNING_VOL = Decimal("19.5")
DEFAULT_THRESHOLDS: dict[str, GasThreshold] = {
    "ch4": GasThreshold("CH4", "%LEL", high=Decimal("25"), high_text="超限"),
    "o2": GasThreshold(
        "O2",
        "%VOL",
        low=Decimal("19.0"),
        high=Decimal("23.5"),
        low_text="低氧报警",
        high_text="富氧",
    ),
    "co": GasThreshold("CO", "ppm", high=Decimal("24"), high_text="超限"),
    "h2s": GasThreshold("H2S", "ppm", high=Decimal("10"), high_text="超限"),
}

# 模组硬件故障类状态仍原样保留；浓度类报警改由数值阈值判定。
SENSOR_FAULT_STATUSES = {
    "data_error",
    "sensor_fault",
    "access_fault",
    "calibration_required",
    "timeout",
    "communication_fault",
    "read_error",
    "over_range",
}


def assess_concentration(
    reading: GasReading,
    thresholds: dict[str, GasThreshold] | None = None,
) -> str | None:
    """按数值判定浓度是否超限；正常返回 None。"""

    rules = thresholds or DEFAULT_THRESHOLDS
    rule = rules.get(reading.channel.lower())
    if rule is None or reading.value is None:
        return None

    if reading.unit and reading.unit != rule.unit:
        return f"{rule.label}状态：unit_mismatch ({reading.unit} / {rule.unit})"
    value = Decimal(reading.value)
    if rule.low is not None and value < rule.low:
        return (
            f"{rule.label}{rule.low_text}："
            f"{value}{rule.unit}<{rule.low}{rule.unit}"
        )
    if rule.high is not None and value > rule.high:
        return (
            f"{rule.label}{rule.high_text}："
            f"{value}{rule.unit}>{rule.high}{rule.unit}"
        )
    return None


def status_message_for_reading(
    reading: GasReading,
    display_name: str,
    thresholds: dict[str, GasThreshold] | None = None,
    *,
    include_raw_status: bool = False,
) -> str | None:
    """实时页面与 CSV 共用浓度判定，模组原始状态独立保留。"""

    if reading.error:
        return f"{display_name}：{reading.error}"

    fault = (reading.status or "").strip().lower()
    if fault in SENSOR_FAULT_STATUSES or fault.startswith("unknown"):
        return f"{display_name}状态：{reading.status}"

    # warming 单独提示，不按浓度报异常
    if fault == "warming":
        return f"{display_name}状态：warming"

    message = assess_concentration(reading, thresholds)
    if reading.channel.lower() == "o2" and reading.unit in ("", "%VOL"):
        if not message and reading.value is not None and reading.value < O2_WARNING_VOL:
            message = f"O2低氧预警：{reading.value}%VOL<{O2_WARNING_VOL}%VOL"
        if fault == "low_alarm":
            # 模组可能在读数回升后仍上报低报。先显示数值判定，再标明模组状态。
            hardware = f"{display_name}传感器低报状态"
            if message:
                hardware = f"{message}；{hardware}"
            elif reading.value is not None:
                hardware += f"，当前浓度 {reading.value}%VOL"
            return f"{hardware}（{fault}）" if include_raw_status else hardware
        if message and fault and fault != "normal":
            return f"{message}；{display_name}状态：{reading.status}"
    if message:
        return message

    # 保留设备的原始报警提示，避免软件阈值未触发时把硬件报警记作正常。
    if fault and fault != "normal":
        return f"{display_name}状态：{reading.status}"
    return None
