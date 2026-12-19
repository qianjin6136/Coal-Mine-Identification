"""基础文本清理辅助函数。"""

from __future__ import annotations


def optional_text(value: object) -> str | None:
    """将可选值转为去首尾空白的字符串，空值或纯空白返回 None。"""

    if value is None:
        return None
    text = str(value).strip()
    return text or None
