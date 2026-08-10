"""根据最终有效编号判定皮带布条，不执行图像异物识别。"""

from __future__ import annotations

from typing import Any, Mapping

from .base import ModuleContext


class ClothRuleModule:
    module_id = "cloth_rule"

    def __init__(self, config: Mapping[str, Any]) -> None:
        self.config = dict(config)
        self.station_numbers = {
            int(value) for value in config.get("station_numbers", [])
        }

    def run(
        self,
        context: ModuleContext,
        station_result: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        del context
        if not self.config.get("enabled", True):
            return {"enabled": False, "status": "disabled", "present": None}
        if not isinstance(station_result, Mapping) or station_result.get("status") != "confirmed":
            return {
                "enabled": True,
                "status": "unavailable",
                "present": None,
                "reason": "station_number_unreadable_for_cloth_rule",
                "source": "station_number_rule",
            }
        try:
            number = int(station_result.get("number"))
        except (TypeError, ValueError):
            return {
                "enabled": True,
                "status": "unavailable",
                "present": None,
                "reason": "station_number_unreadable_for_cloth_rule",
                "source": "station_number_rule",
            }
        return {
            "enabled": True,
            "status": "confirmed",
            "present": number in self.station_numbers,
            "station_number": number,
            "source": "station_number_rule",
        }
