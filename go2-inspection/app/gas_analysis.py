"""气体 CSV 末列状态规范化与批次异常明细。"""

from __future__ import annotations

import math
import re
from typing import Any, Mapping, Sequence


GAS_VALUE_FIELDS = (
    ("CH4", "ch4_value", "ch4_unit"),
    ("O2", "o2_value", "o2_unit"),
    ("CO", "co_value", "co_unit"),
    ("H2S", "h2s_value", "h2s_unit"),
)

GAS_CHANNELS = {
    "ch4": "CH4",
    "o2": "O2",
    "co": "CO",
    "h2s": "H2S",
}

_NORMAL_STATUSES = {"正常", "normal", "ok", "pass", "passed"}
_ABNORMAL_STATUSES = {
    "异常",
    "abnormal",
    "warning",
    "alarm",
    "报警",
    "low_alarm",
    "high_alarm",
    "over_range",
    "stel_alarm",
    "twa_alarm",
}
_NORMAL_CHANNEL_STATUSES = {
    "",
    "none",  # 兼容旧版中文 CSV 导入时把空状态持久化为字符串 "None"
    "正常",
    "normal",
    "ok",
    "pass",
    "passed",
}
_COMMUNICATION_ERROR_MARKERS = (
    "缺少",
    "缺失",
    "不可读",
    "读取失败",
    "超时",
    "故障",
    "CRC",
    "响应长度",
)


def normalize_overall_gas_status(value: Any) -> str:
    """把 CSV 最右侧状态统一为 normal/abnormal/review。"""

    text = str(value or "").strip()
    lowered = text.lower()
    if text in _NORMAL_STATUSES or lowered in _NORMAL_STATUSES:
        return "normal"
    if text in _ABNORMAL_STATUSES or lowered in _ABNORMAL_STATUSES:
        return "abnormal"
    return "review"


def overall_gas_status(sample: Mapping[str, Any]) -> str | None:
    """读取新字段，并兼容升级前已归档在 raw_gas_row 中的末列状态。"""

    direct = sample.get("gas_overall_status")
    if direct not in (None, ""):
        return normalize_overall_gas_status(direct)
    raw = sample.get("raw_gas_row")
    if isinstance(raw, Mapping) and raw:
        last_name = str(next(reversed(raw.keys()))).strip().lower()
        if last_name in {"状态", "status", "result", "结果"}:
            return normalize_overall_gas_status(next(reversed(raw.values())))
    return None


def classify_gas_channel(
    sample: Mapping[str, Any], channel: str
) -> str | None:
    """按单个通道分类；通信失败或缺值返回 ``None``，由汇总层忽略。"""

    if channel not in GAS_CHANNELS:
        raise ValueError(f"unsupported gas channel: {channel}")

    raw_status = str(sample.get(f"{channel}_status") or "").strip().lower()
    error_status = _channel_status_from_error(
        str(sample.get("gas_error") or ""), channel
    )
    channel_status = error_status or raw_status
    if channel_status in _ABNORMAL_STATUSES:
        return "abnormal"

    # 旧格式可能只提供整行“异常”，无法定位具体通道。为保持兼容，仍按四通道异常处理。
    if overall_gas_status(sample) == "abnormal":
        return "abnormal"

    # 本通道明确存在读取错误或未知状态时，即使同一行其他通道有值也只舍弃本通道。
    if channel_status not in _NORMAL_CHANNEL_STATUSES:
        return None

    return "normal" if _finite_float(sample.get(f"{channel}_value")) is not None else None


def analyze_gas_samples(samples: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """按通道舍弃无效读数后汇总整批，并保留全部明确报警行。"""

    gas_samples = [
        sample for sample in samples if str(sample.get("sample_type") or "") == "gas"
    ]
    abnormal_events: list[dict[str, Any]] = []
    review_count = 0
    normal_count = 0
    channel_observations: dict[str, list[str]] = {
        channel: [] for channel in GAS_CHANNELS
    }
    for sample in gas_samples:
        row_statuses: list[str] = []
        for channel in GAS_CHANNELS:
            channel_status = classify_gas_channel(sample, channel)
            if channel_status is not None:
                channel_observations[channel].append(channel_status)
                row_statuses.append(channel_status)
        if "abnormal" in row_statuses:
            abnormal_events.append(
                {
                    "timestamp": str(sample.get("captured_at") or ""),
                    "sample_id": str(sample.get("sample_id") or ""),
                    "data": format_gas_sample_data(sample),
                }
            )
        elif "normal" in row_statuses:
            normal_count += 1
        else:
            review_count += 1
    channel_statuses = {
        channel: (
            "abnormal"
            if "abnormal" in observations
            else "normal"
            if "normal" in observations
            else "review"
        )
        for channel, observations in channel_observations.items()
    }
    status = "abnormal" if "abnormal" in channel_statuses.values() else (
        "review" if "review" in channel_statuses.values() else "normal"
    )
    return {
        "status": status,
        "sample_count": len(gas_samples),
        "normal_count": normal_count,
        "abnormal_count": len(abnormal_events),
        "review_count": review_count,
        "channel_statuses": channel_statuses,
        "abnormal_events": abnormal_events,
    }


def format_gas_sample_data(sample: Mapping[str, Any]) -> str:
    values: list[str] = []
    for label, value_field, unit_field in GAS_VALUE_FIELDS:
        value = sample.get(value_field)
        rendered = "-" if value is None else _format_number(value)
        unit = str(sample.get(unit_field) or "").strip()
        values.append(f"{label} {rendered}{unit}")
    return "，".join(values)


def _format_number(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{number:g}"


def _channel_status_from_error(error: str, channel: str) -> str | None:
    if not error:
        return None
    label = GAS_CHANNELS[channel]
    status_match = re.search(
        rf"(?i)(?:^|[；;])\s*{re.escape(label)}状态[：:]\s*([a-z_]+)",
        error,
    )
    if status_match:
        return status_match.group(1).lower()

    upper_error = error.upper()
    if label in upper_error and any(
        marker in error for marker in _COMMUNICATION_ERROR_MARKERS
    ):
        return "read_error"
    return None


def _finite_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None
