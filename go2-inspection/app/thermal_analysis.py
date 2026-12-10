"""热像温度元数据校验与热源识别。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

from .errors import ValidationError


THERMAL_STATS_METADATA_KEY = "thermal_stats_v1"
THERMAL_STATS_SCHEMA_VERSION = 1
THERMAL_SENSOR_WIDTH = 32
THERMAL_SENSOR_HEIGHT = 24
THERMAL_THRESHOLD_C = 45.0
CHINA_TIMEZONE = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class ThermalStats:
    captured_at: str
    sample_id: str
    minimum_c: float
    maximum_c: float
    average_c: float


@dataclass(frozen=True)
class ThermalEvent:
    sample_key: str
    captured_at: str
    maximum_c: float
    image_path: str | None


@dataclass(frozen=True)
class ThermalAnalysis:
    frame_count: int
    readable_count: int
    unreadable_count: int
    maximum_c: float | None
    events: tuple[ThermalEvent, ...]
    trigger_count: int = 0
    missing_match_count: int = 0


def parse_thermal_stats(
    raw: str | None,
    *,
    expected_timestamp: datetime,
    expected_sample_id: str,
) -> ThermalStats:
    """解析并交叉校验PNG中的机器可读温度统计。"""

    if not raw:
        raise ValidationError(f"missing {THERMAL_STATS_METADATA_KEY} metadata")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValidationError(
            f"invalid {THERMAL_STATS_METADATA_KEY} JSON"
        ) from exc
    if not isinstance(payload, Mapping):
        raise ValidationError(f"{THERMAL_STATS_METADATA_KEY} must be an object")
    if payload.get("schema_version") != THERMAL_STATS_SCHEMA_VERSION:
        raise ValidationError("unsupported thermal metadata schema version")
    if payload.get("width") != THERMAL_SENSOR_WIDTH or payload.get(
        "height"
    ) != THERMAL_SENSOR_HEIGHT:
        raise ValidationError("thermal metadata sensor dimensions must be 32x24")

    try:
        sample_number = int(payload.get("sample_id"))
    except (TypeError, ValueError) as exc:
        raise ValidationError("thermal metadata sample_id must be an integer") from exc
    if f"{sample_number:06d}" != expected_sample_id:
        raise ValidationError("thermal metadata sample_id does not match file name")

    captured_at = _parse_timestamp(payload.get("captured_at"), require_timezone=True)
    expected = _normalize_timestamp(expected_timestamp)
    if captured_at != expected:
        raise ValidationError("thermal metadata captured_at does not match file name")

    minimum = _finite_float(payload.get("minimum_c"), "minimum_c")
    maximum = _finite_float(payload.get("maximum_c"), "maximum_c")
    average = _finite_float(payload.get("average_c"), "average_c")
    if not minimum <= average <= maximum:
        raise ValidationError("thermal metadata must satisfy minimum <= average <= maximum")
    return ThermalStats(
        captured_at=expected.isoformat(),
        sample_id=expected_sample_id,
        minimum_c=minimum,
        maximum_c=maximum,
        average_c=average,
    )


def analyze_thermal_samples(
    samples: Sequence[Mapping[str, Any]],
    *,
    trigger_times: set[str],
    threshold_c: float = THERMAL_THRESHOLD_C,
) -> ThermalAnalysis:
    """只分析与可见光触发时间完全匹配的热像。"""

    triggers = {_parse_timestamp(value) for value in trigger_times}
    matched_times: set[datetime] = set()
    frame_count = 0
    readable: list[tuple[Mapping[str, Any], float, datetime]] = []
    for sample in samples:
        if not sample.get("thermal_stored_path"):
            continue
        try:
            captured_at = _parse_timestamp(sample.get("captured_at"))
        except ValidationError:
            continue
        if captured_at not in triggers:
            continue
        matched_times.add(captured_at)
        frame_count += 1
        maximum = _optional_finite_float(sample.get("thermal_maximum_c"))
        metadata_status = str(sample.get("thermal_metadata_status") or "")
        if (
            maximum is None or metadata_status not in {"", "valid"}
            or not Path(str(sample["thermal_stored_path"])).is_file()
        ):
            continue
        readable.append((sample, maximum, captured_at))

    raw_candidates: list[tuple[Mapping[str, Any], float, datetime]] = [
        item for item in readable if item[1] > threshold_c
    ]
    raw_candidates.sort(key=lambda item: (item[2], str(item[0].get("sample_key") or "")))

    candidates: list[ThermalEvent] = []
    for sample, maximum, captured_at in raw_candidates:
        event = ThermalEvent(
            sample_key=str(sample.get("sample_key") or ""),
            captured_at=captured_at.isoformat(),
            maximum_c=maximum,
            image_path=str(sample.get("thermal_stored_path") or "") or None,
        )
        candidates.append(event)

    maximum_values = [item[1] for item in readable]
    return ThermalAnalysis(
        frame_count=frame_count,
        readable_count=len(readable),
        unreadable_count=frame_count - len(readable),
        maximum_c=max(maximum_values) if maximum_values else None,
        events=tuple(candidates),
        trigger_count=len(triggers),
        missing_match_count=len(triggers - matched_times),
    )


def _parse_timestamp(value: Any, *, require_timezone: bool = False) -> datetime:
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValidationError("thermal timestamp must be ISO-8601") from exc
    if result.tzinfo is None:
        if require_timezone:
            raise ValidationError("thermal metadata captured_at must include timezone")
        result = result.replace(tzinfo=CHINA_TIMEZONE)
    return _normalize_timestamp(result)


def _normalize_timestamp(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=CHINA_TIMEZONE)
    return value.astimezone(CHINA_TIMEZONE)


def _finite_float(value: Any, name: str) -> float:
    result = _optional_finite_float(value)
    if result is None:
        raise ValidationError(f"thermal metadata {name} must be finite")
    return result


def _optional_finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None
