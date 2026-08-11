"""从配置构建并执行全部独立巡检模块。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..domain import CaptureMetadata
from ..errors import ConfigurationError
from .analog_meter import AnalogMeterModule
from .base import InspectionModule, ModuleContext
from .coal_rule import CoalRuleModule
from .cloth_rule import ClothRuleModule
from .indicator_lights import IndicatorLightsModule
from .station_number import StationNumberModule


class ModuleRegistry:
    """保持固定模块顺序并隔离每个模块的错误。"""

    def __init__(
        self,
        modules: Sequence[InspectionModule],
        *,
        station_timeout_seconds: float = 20.0,
        station_one_confidence: float = 0.46,
    ) -> None:
        self.modules = tuple(modules)
        self.station_timeout_seconds = float(station_timeout_seconds)
        self.station_one_confidence = float(station_one_confidence)

    def describe(self, *, detector_configured: bool) -> dict[str, dict[str, Any]]:
        """返回无需抓拍即可查看的模块启用/就绪状态。"""

        summary: dict[str, dict[str, Any]] = {}
        for module in self.modules:
            config = getattr(module, "config", {})
            enabled = bool(config.get("enabled", True))
            status = "ready"
            reason: str | None = None
            if not enabled:
                status = "disabled"
                reason = str(config.get("reason", "disabled_by_configuration"))
            elif isinstance(module, IndicatorLightsModule) and not config.get(
                "model_ready", True
            ):
                status = "unavailable"
                reason = str(config.get("reason") or "indicator_lights_not_ready")
            elif (
                isinstance(module, StationNumberModule)
                and module.recognition_mode == "image_classifier"
                and module.recognizer is None
            ):
                status = "unavailable"
                reason = "station_image_classifier_not_trained"
            elif (
                isinstance(module, StationNumberModule)
                and module.recognition_mode != "image_classifier"
            ):
                status = "metadata_only"
                reason = "station_number_uses_capture_metadata"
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
        enabled_module_ids: set[str] | None = None,
    ) -> dict[str, dict[str, Any]]:
        context = ModuleContext(
            metadata=metadata,
            image_paths=image_paths,
            objects=objects,
            detector_configured=detector_configured,
        )
        results: dict[str, dict[str, Any]] = {}
        for module in self.modules:
            if (
                enabled_module_ids is not None
                and module.module_id not in enabled_module_ids
            ):
                results[module.module_id] = {
                    "enabled": True,
                    "status": "skipped",
                    "reason": "inactive_visual_sequence_phase",
                }
                continue
            try:
                if isinstance(module, (CoalRuleModule, ClothRuleModule)):
                    results[module.module_id] = module.run(
                        context, results.get("station_number")
                    )
                else:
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

    sequence = config.get("visual_sequence", {})
    if not isinstance(sequence, Mapping):
        sequence = {}
    return ModuleRegistry(
        [
            StationNumberModule(config.get("station_number", {}), project_root),
            CoalRuleModule(config.get("coal_rule", {})),
            ClothRuleModule(config.get("cloth_rule", {})),
            IndicatorLightsModule(config.get("indicator_lights", {})),
            AnalogMeterModule(config.get("analog_meter", {})),
        ],
        station_timeout_seconds=float(
            sequence.get("station_timeout_seconds", 20.0)
        ),
        station_one_confidence=float(
            sequence.get("station_one_confidence", 0.46)
        ),
    )
