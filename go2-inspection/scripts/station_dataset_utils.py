"""编号牌检测集和数字分类集共用的配置读取、路径解析与扩框逻辑。"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.errors import ValidationError

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_mapping(path: Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, Mapping):
        raise ValidationError(f"configuration must be a JSON object: {path}")
    return dict(value)


def resolve_project_path(value: object) -> Path | None:
    """配置中的相对路径以项目目录为基准，与启动命令所在目录无关。"""
    if value is None:
        return None
    path = Path(str(value))
    return (path if path.is_absolute() else PROJECT_ROOT / path).resolve()


def expand_bbox(
    bbox: tuple[int, int, int, int],
    width: int,
    height: int,
    fraction: float,
) -> tuple[int, int, int, int]:
    """按长边比例向四周至少扩展两像素，再裁到图像边界。"""
    x1, y1, x2, y2 = bbox
    padding = max(2, round(max(x2 - x1, y2 - y1) * fraction))
    return (
        max(0, x1 - padding),
        max(0, y1 - padding),
        min(width, x2 + padding),
        min(height, y2 + padding),
    )
