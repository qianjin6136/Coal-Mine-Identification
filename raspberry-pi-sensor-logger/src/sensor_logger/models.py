"""采集器在各模块之间传递的数据模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path


@dataclass(frozen=True)
class GasReading:
    """一个气体通道的一次读数。"""

    channel: str
    slave_id: int
    value: Decimal | None
    unit: str = ""
    status: str = "unknown"
    error: str = ""


@dataclass(frozen=True)
class GasSampleResult:
    """一次独立气体采样产生的文件和错误。"""

    sample_id: int
    timestamp: datetime
    csv_path: Path | None
    errors: tuple[str, ...] = ()
    readings: tuple[GasReading, ...] = ()


@dataclass(frozen=True)
class ImagePairResult:
    """一次共享时间戳的热像与可见光采集结果。"""

    sample_id: int
    timestamp: datetime
    thermal_path: Path | None
    visible_path: Path | None
    errors: tuple[str, ...] = ()
    maximum_c: float | None = None
    thermal_png: bytes | None = field(default=None, repr=False, compare=False)
