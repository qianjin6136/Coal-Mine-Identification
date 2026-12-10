"""共用可见光模型的目标定位与红外触发。"""

from typing import Any, Mapping

from .base import ModuleContext


DETECTION_ONLY_IDS = ("speed_limit_sign", "temperature_sign", "obstacle", "crack_warning")
THERMAL_MODULE_ID = "station_temperature"
VISUAL_MODULE_TYPES = {
    **{module_id: module_id for module_id in DETECTION_ONLY_IDS},
    "station_number": "station_marker",
    "digital_meter": "digital_meter",
    "analog_meter": "analog_meter",
}


class DetectionModule:
    def __init__(self, module_id: str, config: Mapping[str, Any]) -> None:
        self.module_id = module_id
        self.config = dict(config)

    def run(self, context: ModuleContext) -> dict[str, Any]:
        if not self.config.get("enabled", True):
            return {"enabled": False, "status": "disabled"}
        if self.module_id == THERMAL_MODULE_ID:
            # 这里只记录触发；离线批次按采集时间匹配并分析已归档的热像。
            triggered = any(item.get("type") == "station_marker" for item in context.objects)
            return {"enabled": True, "status": "triggered" if triggered else "waiting_for_marker"}
        if not context.detector_configured or (
            context.supported_types is not None and self.module_id not in context.supported_types
        ):
            return {"enabled": True, "status": "waiting_for_model", "reason": "visual_model_unavailable"}
        count = sum(item.get("type") == self.module_id for item in context.objects)
        return {"enabled": True, "status": "detected" if count else "not_detected", "count": count}
