"""把可选的 Ultralytics YOLO 模型输出适配为应用领域对象。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping

from ..domain import BoundingBox, CaptureMetadata, Detection
from ..errors import ConfigurationError
from ..image_io import read_bgr_image


class UltralyticsDetector:
    """加载一次 YOLO 权重，并按类别配置转换每张图的预测结果。"""

    name = "ultralytics"
    runtime_mode = "gpu"
    configured = True

    def __init__(
        self,
        weights: Path,
        class_config: Mapping[str, Any],
        confidence: float = 0.35,
        config_dir: Path | None = None,
        device: int | str | None = None,
        require_cuda: bool = False,
    ) -> None:
        if not weights.exists():
            raise ConfigurationError(f"detector weights not found: {weights}")
        if config_dir is not None:
            config_dir.mkdir(parents=True, exist_ok=True)
            os.environ.setdefault("YOLO_CONFIG_DIR", str(config_dir))
        try:
            # Ultralytics 体积较大且为可选依赖，仅在选择该后端时才导入。
            from ultralytics import YOLO
        except ImportError as exc:
            raise ConfigurationError(
                "ultralytics is not installed; install the 'vision' dependencies"
            ) from exc
        if require_cuda:
            try:
                import torch
            except ImportError as exc:
                raise ConfigurationError(
                    "PyTorch is required for GPU inference"
                ) from exc
            if not torch.cuda.is_available():
                raise ConfigurationError(
                    "CUDA GPU is not available to PyTorch"
                )
            if device is None:
                device = 0
        self.model = YOLO(str(weights))
        self.class_config = class_config
        self.confidence = confidence
        self.device = device

    def detect(
        self,
        image_path: Path,
        metadata: CaptureMetadata,
        frame_index: int,
        *,
        allowed_types: set[str] | None = None,
    ) -> list[Detection]:
        predict_options: dict[str, Any] = {
            "source": str(image_path),
            "conf": self.confidence,
            "verbose": False,
        }
        if self.device is not None:
            predict_options["device"] = self.device
        if allowed_types is not None:
            model_names = self.model.names
            name_items = (
                model_names.items()
                if isinstance(model_names, Mapping)
                else enumerate(model_names)
            )
            class_indexes = [
                int(index)
                for index, model_name in name_items
                if self._configured_type(str(model_name)) in allowed_types
            ]
            if not class_indexes:
                return []
            predict_options["classes"] = class_indexes
        detections = self._predict(predict_options, frame_index)
        # 远处细裂缝在常规缩放后可能消失。空帧才按原阈值做高分辨率复查。
        if (not detections and metadata.is_live_patrol
                and (allowed_types is None or "crack" in allowed_types)):
            cracks = [int(i) for i, name in self.model.names.items() if self._configured_type(name) == "crack"]
            if cracks:
                detections = self._predict({**predict_options, "classes": cracks, "imgsz": 1120}, frame_index)
        # Preserve fine crack detail in tall or wide tunnel photographs.
        if allowed_types is None or "crack" in allowed_types:
            image = read_bgr_image(image_path)
            if image is not None:
                height, width = image.shape[:2]
                long_edge, short_edge = max(height, width), min(height, width)
                if long_edge > 1.8 * short_edge:
                    indexes = [int(i) for i, name in self.model.names.items() if self._configured_type(name) == "crack"]
                    if indexes:
                        step = max(1, short_edge // 2)
                        starts = sorted(set(range(0, long_edge - short_edge + 1, step)) | {long_edge - short_edge})
                        for start in starts:
                            tile = image[start:start+short_edge] if height > width else image[:, start:start+short_edge]
                            options = {**predict_options, "source": tile, "classes": indexes}
                            offset = (0, start) if height > width else (start, 0)
                            detections.extend(self._predict(options, frame_index, offset))
        return self._deduplicate(detections)

    def _predict(self, options, frame_index, offset=(0, 0)) -> list[Detection]:
        predictions = self.model.predict(**options)
        detections: list[Detection] = []
        if not predictions:
            return detections
        result = predictions[0]
        names = result.names
        for box in result.boxes:
            class_index = int(box.cls[0].item())
            model_name = str(names[class_index])
            # 配置文件把训练标签映射为稳定的业务类型、编号和中文名称。
            config = self.class_config.get(model_name, {})
            class_id = str(config.get("id", model_name))
            confidence = float(box.conf[0].item())
            attributes = dict(config.get("attributes", {}))
            class_cn = str(config.get("name_cn", class_id))
            detections.append(
                Detection(
                    type=str(config.get("type", model_name.split("_", 1)[0])),
                    class_id=class_id,
                    class_cn=class_cn,
                    bbox=BoundingBox.from_sequence([value + offset[index % 2] for index, value in enumerate(box.xyxy[0].tolist())]),
                    confidence=confidence,
                    attributes=attributes,
                    source_frame=frame_index,
                )
            )
        return detections

    @staticmethod
    def _deduplicate(detections: list[Detection]) -> list[Detection]:
        def area(box):
            return (box.x2 - box.x1) * (box.y2 - box.y1)

        # Prefer the more complete crack extent where overlapping tiles saw it.
        cracks = sorted((item for item in detections if item.type == "crack"),
                        key=lambda item: area(item.bbox) * item.confidence, reverse=True)
        kept = []
        for item in cracks:
            box = item.bbox
            for other in kept:
                b = other.bbox
                overlap = max(0, min(box.x2, b.x2) - max(box.x1, b.x1)) * max(0, min(box.y2, b.y2) - max(box.y1, b.y1))
                if overlap / min(area(box), area(b)) >= .45:
                    break
            else:
                kept.append(item)
        return [item for item in detections if item.type != "crack"] + kept

    def _configured_type(self, model_name: str) -> str:
        config = self.class_config.get(model_name, {})
        return str(
            config.get("type")
            or config.get("id")
            or model_name.split("_", 1)[0]
        )
