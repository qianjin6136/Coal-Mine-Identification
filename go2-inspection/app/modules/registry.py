"""从配置构建并执行全部独立巡检模块。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..domain import CaptureMetadata
from ..errors import ConfigurationError
from .analog_meter import AnalogMeterModule
from .base import InspectionModule, ModuleContext
from .detection import (
    DETECTION_ONLY_IDS,
    THERMAL_MODULE_ID,
    VISUAL_MODULE_TYPES,
    DetectionModule,
)
from .digital_meter import DigitalMeterModule
from .station_number import StationNumberModule


class ModuleRegistry:
    """保持固定模块顺序并隔离每个模块的错误。"""

    def __init__(
        self,
        modules: Sequence[InspectionModule],
    ) -> None:
        self.modules = tuple(modules)

    def describe(
        self, *, detector_configured: bool, supported_types: set[str] | None = None,
    ) -> dict[str, dict[str, Any]]:
        """返回无需抓拍即可查看的模块启用/就绪状态。"""

        summary: dict[str, dict[str, Any]] = {}
        enabled_by_id = {
            module.module_id: module.config.get("enabled", True) for module in self.modules
        }
        for module in self.modules:
            config = module.config
            enabled = bool(config.get("enabled", True))
            required_type = (
                "station_marker" if module.module_id == THERMAL_MODULE_ID
                else VISUAL_MODULE_TYPES.get(module.module_id)
            )
            model_available = detector_configured and (
                supported_types is None or required_type in supported_types
            )
            station_uses_metadata = (
                isinstance(module, StationNumberModule)
                and module.recognition_mode != "image_classifier"
            )
            offline_fallback = (
                isinstance(module, StationNumberModule)
                and (module.allow_full_frame_fallback or not module.use_detector_roi)
            ) or (
                isinstance(module, AnalogMeterModule) and config.get("allow_image_fallback", True)
            )
            status = "ready"
            reason: str | None = None
            if not enabled:
                status = "disabled"
                reason = str(config.get("reason", "disabled_by_configuration"))
            elif module.module_id == THERMAL_MODULE_ID:
                if not enabled_by_id.get("station_number"):
                    status, reason = "unavailable", "station_marker_disabled"
                elif not model_available:
                    status, reason = "waiting_for_model", "visual_model_unavailable"
                else:
                    status, reason = "waiting_for_marker", "thermal_needs_synced_marker"
            elif station_uses_metadata:
                status, reason = "metadata_only", "station_number_uses_capture_metadata"
            elif not model_available and not offline_fallback:
                status, reason = "waiting_for_model", "visual_model_unavailable"
            elif isinstance(module, StationNumberModule) and module.recognizer is None:
                status = "unavailable"
                reason = "station_image_classifier_not_trained"
            summary[module.module_id] = {
                "enabled": enabled,
                "status": status,
            }
            if reason is not None:
                summary[module.module_id]["reason"] = reason
        return summary

    def run(
        self,
        metadata: CaptureMetadata,
        image_paths: Sequence[Path],
        objects: Sequence[dict[str, Any]],
        *,
        detector_configured: bool,
        supported_types: set[str] | None = None,
    ) -> dict[str, dict[str, Any]]:
        context = ModuleContext(
            metadata=metadata,
            image_paths=image_paths,
            objects=objects,
            detector_configured=detector_configured,
            supported_types=supported_types,
        )
        results: dict[str, dict[str, Any]] = {}
        for module in self.modules:
            try:
                results[module.module_id] = module.run(context)
            except Exception as exc:
                # 一个小模块失败不能阻止其他模块保存结果。
                results[module.module_id] = {
                    "enabled": True,
                    "status": "failed",
                    "reason": str(exc),
                }
        return results


def build_module_registry(
    config_path: Path,
    project_root: Path,
) -> ModuleRegistry:
    try:
        config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigurationError(f"module configuration not found: {config_path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"invalid module configuration: {config_path}") from exc
    if not isinstance(config, Mapping):
        raise ConfigurationError("module configuration must be a JSON object")
    return build_module_registry_from_config(config, project_root)


def build_module_registry_from_config(
    config: Mapping[str, Any],
    project_root: Path,
) -> ModuleRegistry:
    """从已合并的配置快照构建模块，供运行时热更新使用。"""

    return ModuleRegistry(
        [
            *(
                DetectionModule(module_id, config.get(module_id, {}))
                for module_id in DETECTION_ONLY_IDS
            ),
            StationNumberModule(config.get("station_number", {}), project_root),
            DetectionModule(THERMAL_MODULE_ID, config.get(THERMAL_MODULE_ID, {})),
            DigitalMeterModule(config.get("digital_meter", {})),
            AnalogMeterModule(config.get("analog_meter", {})),
        ]
    )
