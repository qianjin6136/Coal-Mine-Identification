"""同步执行短连拍检测、跨帧融合和证据图生成。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from .annotation import annotate_image
from .detectors.base import DetectionBackend
from .domain import CaptureMetadata, Detection, InspectionResult
from .meters.analog import classify_pointer_status, angular_distance_deg
from .meters.digital import majority_vote_readings
from .meters.processor import MeterProcessor
from .modules.registry import ModuleRegistry
from .modules.visual_targets import classify_indicator
from .image_io import read_bgr_image


class InspectionPipeline:
    """与检测器实现解耦的单次巡检处理流水线。"""

    def __init__(
        self,
        detector: DetectionBackend,
        processed_root: Path,
        stations: dict[str, Any] | None = None,
        fusion_iou: float = 0.45,
        meter_processor: MeterProcessor | None = None,
        module_registry: ModuleRegistry | None = None,
    ) -> None:
        self.detector = detector
        self.processed_root = Path(processed_root)
        self.stations = stations or {}
        self.fusion_iou = fusion_iou
        self.meter_processor = meter_processor
        self.module_registry = module_registry
        self._visual_sequence_states: dict[str, dict[str, Any]] = {}

    def reset_visual_sequence(self, batch_id: str) -> None:
        """批次开始或重试时，从编号优先阶段重新计时。"""

        self._visual_sequence_states.pop(str(batch_id), None)

    def observe_station_number(self, metadata: CaptureMetadata, station: object) -> bool:
        """处理实时或已保存的编号结果，使续跑沿用同一切换条件。"""

        if (
            not isinstance(station, dict)
            or station.get("status") != "confirmed"
            or station.get("number") != 5
        ):
            return False
        sequence = self._visual_sequence_for(metadata)
        state = self._visual_sequence_states[sequence["key"]]
        state.update(phase="facility", switch_reason="confirmed_station_5")
        return True

    def process(
        self, metadata: CaptureMetadata, image_paths: Sequence[Path]
    ) -> InspectionResult:
        """逐帧检测后汇总目标，并基于首帧生成标注证据图。"""

        sequence = self._visual_sequence_for(metadata)
        phase = str(sequence["phase"])
        allowed_types = (
            {"station_marker"}
            if phase == "station_number"
            else {"digital_meter", "analog_meter", "crack", "indicator_lights"}
        )
        if self.module_registry is not None:
            for module in self.module_registry.modules:
                if not module.config.get("enabled", True):
                    allowed_types.discard(
                        "station_marker" if module.module_id == "station_number" else module.module_id
                    )
        frame_detections: list[list[Detection]] = []
        warnings: list[str] = []
        for frame_index, image_path in enumerate(image_paths):
            detections = self.detector.detect(
                image_path,
                metadata,
                frame_index,
                allowed_types=allowed_types,
            )
            detections = [
                item
                for item in detections
                if item.type in allowed_types or item.class_id in allowed_types
            ]
            if metadata.is_live_patrol:
                detections = filter_panel_labels(detections)
            if self.meter_processor is not None and phase == "facility":
                warnings.extend(
                    self.meter_processor.enrich_frame(
                        detections,
                        image_path,
                        metadata,
                    )
                )
            if any(item.type == "indicator_lights" for item in detections):
                image = read_bgr_image(image_path)
                if image is not None:
                    verified = []
                    for item in detections:
                        if item.type == "indicator_lights":
                            x1, y1, x2, y2 = map(int, item.bbox.to_list())
                            roi = image[max(0, y1):y2, max(0, x1):x2]
                            state = classify_indicator(roi)
                            if state is None:
                                if not metadata.is_live_patrol:
                                    continue
                                state = {"color": "unknown", "status": "uncertain"}
                            item.attributes.update(state)
                        verified.append(item)
                    detections = verified
            frame_detections.append(detections)

        # 短连拍中同一目标常被重复检出，先融合再对外输出可减少重复告警。
        fused = fuse_detections(frame_detections, self.fusion_iou)
        location_text = "位置待确认" if metadata.is_live_patrol else self._location_text(metadata.station_id)
        objects = [detection.to_dict(location_text) for detection in fused]
        if not self.detector.configured:
            warnings.append(
                "detector_not_configured: capture stored successfully; add model weights later"
            )
        modules = (
            self.module_registry.run(
                metadata,
                image_paths,
                objects,
                detector_configured=self.detector.configured,
                enabled_module_ids=(
                    {"station_number"}
                    if phase == "station_number"
                    else {"digital_meter", "analog_meter", "crack", "indicator_lights"}
                ),
            )
            if self.module_registry is not None
            else {}
        )
        sequence_result = dict(sequence)
        station_result = modules.get("station_number")
        if phase == "station_number" and self.observe_station_number(metadata, station_result):
            sequence_result["next_phase"] = "facility"
            sequence_result["switch_reason"] = "confirmed_station_5"
        modules["visual_sequence"] = sequence_result
        objects = merge_module_detections(objects, modules)

        annotated_relative: str | None = None
        if image_paths:
            # 首帧通常是主视角；证据图失败不应使已经得到的结构化结果作废。
            destination = (
                self.processed_root / metadata.capture_id / "annotated_frame_01.jpg"
            )
            try:
                annotate_image(image_paths[0], destination, objects)
                annotated_relative = str(destination)
            except (RuntimeError, OSError) as exc:
                warnings.append(f"annotation_failed: {exc}")

        return InspectionResult(
            capture_id=metadata.capture_id,
            station_id=metadata.station_id,
            capture_pose=metadata.robot_pose,
            objects=objects,
            modules=modules,
            warnings=warnings,
            annotated_image=annotated_relative,
        )

    def _visual_sequence_for(self, metadata: CaptureMetadata) -> dict[str, Any]:
        key = str(metadata.batch_id or f"live:{metadata.camera_id}")
        captured_at = datetime.fromisoformat(
            metadata.capture_time.replace("Z", "+00:00")
        )
        state = self._visual_sequence_states.get(key)
        station_enabled = self.module_registry is None or any(
            module.module_id == "station_number" and module.config.get("enabled", True)
            for module in self.module_registry.modules
        )
        if metadata.is_live_patrol:
            station_enabled = False
        if state is None:
            state = {
                "phase": "station_number" if station_enabled else "facility",
                "started_at": captured_at,
                "switch_reason": None,
            }
            self._visual_sequence_states[key] = state
        if not station_enabled:
            state.update(phase="facility", switch_reason="station_number_disabled")
        elapsed = max(
            0.0,
            (captured_at - state["started_at"]).total_seconds(),
        )
        return {
            "key": key,
            "phase": state["phase"],
            "elapsed_seconds": round(elapsed, 3),
            "switch_number": 5,
            "switch_reason": state.get("switch_reason"),
        }

    def _location_text(self, station_id: str) -> str:
        station = self.stations.get(station_id, {})
        return str(station.get("location_name", f"{station_id}号区段"))



def filter_panel_labels(detections: list[Detection]) -> list[Detection]:
    """固定控制柜有三块并排数字表。仅在整排清晰可见时排除下方的小字标签。"""
    meters = [item for item in detections if item.type == "digital_meter"]
    row = [item.bbox for item in meters if item.confidence >= 0.65]
    if len(meters) <= 3 or len(row) != 3:
        return detections
    # 三块表应有共同的水平截线，且水平方向不重叠。
    row.sort(key=lambda box: box.x1)
    if max(box.y1 for box in row) >= min(box.y2 for box in row):
        return detections
    if any(a.x2 > b.x1 for a, b in zip(row, row[1:])):
        return detections

    def is_label(item: Detection) -> bool:
        if item.type != "digital_meter" or item.confidence >= 0.5:
            return False
        box = item.bbox
        for meter in row:
            height = meter.y2 - meter.y1
            if (meter.x1 < (box.x1 + box.x2) / 2 < meter.x2
                    and meter.y2 <= box.y1 < meter.y2 + height / 2
                    and box.x2 - box.x1 < (meter.x2 - meter.x1) / 2
                    and box.y2 - box.y1 < height / 2):
                return True
        return False

    return [item for item in detections if not is_label(item)]


def merge_module_detections(
    objects: list[dict[str, Any]],
    modules: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """把模块产出的检测框并入 objects，供证据图与报告复用。"""

    merged = list(objects)
    existing_types = {str(item.get("type") or "") for item in merged}

    def _extend(items: Any) -> None:
        if not isinstance(items, list):
            return
        for item in items:
            if isinstance(item, dict):
                merged.append(item)

    analog = modules.get("analog_meter") if isinstance(modules, dict) else None
    if isinstance(analog, dict) and analog.get("status") == "confirmed":
        # Prefer module meters when detector did not already emit analog boxes.
        if "analog_meter" not in existing_types:
            _extend(analog.get("meters"))
    return merged


def fuse_detections(
    frame_detections: Sequence[Sequence[Detection]],
    iou_threshold: float = 0.45,
) -> list[Detection]:
    """按类别和空间重叠度融合短连拍中的重复目标，避免合并相邻同类物体。"""

    clusters: list[list[Detection]] = []
    for detections in frame_detections:
        for detection in detections:
            best_cluster: list[Detection] | None = None
            best_iou = 0.0
            for cluster in clusters:
                # 以簇内最高置信度框作为空间基准，降低低质量框造成的匹配漂移。
                representative = max(cluster, key=lambda item: item.confidence)
                if (
                    representative.type != detection.type
                    or representative.class_id != detection.class_id
                ):
                    continue
                overlap = representative.bbox.iou(detection.bbox)
                if overlap >= iou_threshold and overlap > best_iou:
                    best_iou = overlap
                    best_cluster = cluster
            if best_cluster is None:
                clusters.append([detection])
            else:
                best_cluster.append(detection)

    fused: list[Detection] = []
    for cluster in clusters:
        # 保留最可信的一次检测，同时记录该目标实际出现过的帧数。
        representative = max(cluster, key=lambda item: item.confidence)
        representative.attributes = {
            **representative.attributes,
            "observations": len({item.source_frame for item in cluster}),
        }
        _aggregate_meter_measurements(cluster, representative)
        fused.append(representative)
    return sorted(fused, key=lambda item: item.confidence, reverse=True)


def _aggregate_meter_measurements(
    cluster: Sequence[Detection],
    representative: Detection,
) -> None:
    """把各帧私有测量值汇总为对外稳定的仪表字段。"""

    if representative.type == "digital_meter":
        readings = [item.attributes.get("_digital_text") for item in cluster]
        reading = majority_vote_readings(
            [value if isinstance(value, str) else None for value in readings],
            min_agreement=2 if len(cluster) >= 2 else 1,
        )
        representative.attributes.update(
            {
                "status": reading.status,
                "raw_text": reading.raw_text,
                "value": reading.value,
                "reading_confidence": round(reading.confidence, 6),
                "reading_votes": reading.votes,
            }
        )
        _remove_private_attributes(representative)
        return
    if representative.type != "analog_meter":
        _remove_private_attributes(representative)
        return

    measurements = [
        (
            float(item.attributes["_pointer_angle_deg"]),
            float(item.attributes.get("_pointer_confidence", 0.0)),
        )
        for item in cluster
        if item.attributes.get("_pointer_angle_deg") is not None
    ]
    reference = next(
        (
            item.attributes.get("_analog_reference")
            for item in cluster
            if isinstance(item.attributes.get("_analog_reference"), dict)
        ),
        None,
    )
    if reference is None:
        representative.attributes.update(
            {
                "status": "uncertain",
                "meter_confidence": 0.0,
                "reason": "analog_reference_missing",
            }
        )
        _remove_private_attributes(representative)
        return
    angle: float | None = None
    confidence = 0.0
    if measurements:
        # 使用 medoid 而非普通中位数，可正确处理 359°、0°、1° 的跨零情况。
        angle, confidence = min(
            measurements,
            key=lambda candidate: sum(
                angular_distance_deg(candidate[0], other[0])
                for other in measurements
            ),
        )
    status = classify_pointer_status(
        angle,
        float(reference["normal_angle_deg"]),
        float(reference["tolerance_deg"]),
        confidence,
        float(reference.get("min_confidence", 0.55)),
    )
    status_dict = status.to_dict()
    representative.attributes.update(
        {
            "status": status_dict["status"],
            "meter_confidence": status_dict["confidence"],
            "angle_deg_internal": status_dict["angle_deg_internal"],
            "reference_angle_deg_internal": status_dict[
                "reference_angle_deg_internal"
            ],
            "delta_deg_internal": status_dict["delta_deg_internal"],
            "reason": status_dict["reason"],
        }
    )
    _remove_private_attributes(representative)


def _remove_private_attributes(detection: Detection) -> None:
    detection.attributes = {
        key: value
        for key, value in detection.attributes.items()
        if not key.startswith("_")
    }
