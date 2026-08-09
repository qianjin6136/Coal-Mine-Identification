"""按已确认编号和运行时异常编号列表判定煤堆有无。"""

from __future__ import annotations

from typing import Any, Mapping

from .base import ModuleContext


class CoalPresenceModule:
    module_id = "coal_presence"

    def __init__(self, config: Mapping[str, Any]) -> None:
        self.config = dict(config)

    def run(
        self,
        context: ModuleContext,
        station_result: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        del context
        if not self.config.get("enabled", True):
            return {"enabled": False, "status": "disabled", "present": None}
        abnormal_numbers = {
            int(value)
            for value in self.config.get("abnormal_station_numbers", [])
        }
        if not abnormal_numbers:
            return {
                "enabled": True,
                "status": "confirmed",
                "present": False,
                "reason": "no_abnormal_station_numbers_configured",
                "detections": [],
                "source": "station_number_rule",
            }
        if not isinstance(station_result, Mapping) or station_result.get(
            "status"
        ) != "confirmed":
            return {
                "enabled": True,
                "status": "unavailable",
                "present": None,
                "reason": "station_number_unreadable_for_coal_rule",
                "detections": [],
                "source": "station_number_rule",
            }
        try:
            number = int(station_result.get("number"))
        except (TypeError, ValueError):
            return {
                "enabled": True,
                "status": "unavailable",
                "present": None,
                "reason": "station_number_unreadable_for_coal_rule",
                "detections": [],
                "source": "station_number_rule",
            }
        present = number in abnormal_numbers
        return {
            "enabled": True,
            "status": "confirmed",
            "present": present,
            "station_number": number,
            "detections": [],
            "source": "station_number_rule",
        }
