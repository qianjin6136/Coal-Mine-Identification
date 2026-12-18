"""LED数字表定位、自动读数与证据汇总。"""

from typing import Any, Mapping

from .base import ModuleContext


class DigitalMeterModule:
    module_id = "digital_meter"

    def __init__(self, config: Mapping[str, Any]) -> None:
        self.config = dict(config)

    def run(self, context: ModuleContext) -> dict[str, Any]:
        if not self.config.get("enabled", True):
            return {"enabled": False, "status": "disabled"}
        meters = sorted(
            (item for item in context.objects if item.get("type") == self.module_id),
            key=lambda item: (item.get("bbox_xyxy") or [0])[0],
        )
        return {
            "enabled": True,
            "status": "confirmed" if any(item.get("status") == "confirmed" for item in meters) else ("unreadable" if meters else "unavailable"),
            "meters": meters,
            "readings": [item.get("raw_text") for item in meters if item.get("status") == "confirmed"],
            "count": len(meters),
            "confidence": max((item["confidence"] for item in meters), default=0.0),
        }
