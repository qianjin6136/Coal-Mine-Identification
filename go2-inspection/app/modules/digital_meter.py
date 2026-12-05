"""LED数字表定位与证据汇总。"""

from typing import Any, Mapping

from .base import ModuleContext


class DigitalMeterModule:
    module_id = "digital_meter"

    def __init__(self, config: Mapping[str, Any]) -> None:
        self.config = dict(config)

    def run(self, context: ModuleContext) -> dict[str, Any]:
        if not self.config.get("enabled", True):
            return {"enabled": False, "status": "disabled"}
        meters = [item for item in context.objects if item.get("type") == self.module_id]
        return {
            "enabled": True,
            "status": "confirmed" if meters else "unavailable",
            "count": len(meters),
            "confidence": max((item["confidence"] for item in meters), default=0.0),
        }
