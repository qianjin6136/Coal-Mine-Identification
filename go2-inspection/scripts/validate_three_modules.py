"""在三类现场样本上执行最新 YOLO 权重并保存逐图框选证据。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.detectors.ultralytics_backend import UltralyticsDetector
from app.domain import CaptureMetadata
from app.modules.registry import build_module_registry_from_config
from app.pipeline import InspectionPipeline
MODULE_SAMPLES = {
    "belt_number": PROJECT_ROOT / "sample" / "field_v3" / "number_without_cloth",
    "substation": PROJECT_ROOT / "sample" / "field_v3" / "light_both",
    "pump_room": PROJECT_ROOT / "sample" / "field_v3" / "pointertable",
}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--weights",
        type=Path,
        default=PROJECT_ROOT
        / "runtime_data"
        / "models"
        / "field_detect_v2_manual_corrected_grouped_best.pt",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "runtime_data" / "validation" / "three_modules",
    )
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--device", default="0")
    args = parser.parse_args()

    from PIL import Image

    class_config = json.loads(
        (PROJECT_ROOT / "configs" / "classes.json").read_text(encoding="utf-8")
    )
    module_config = json.loads(
        (PROJECT_ROOT / "configs" / "modules.json").read_text(encoding="utf-8")
    )
    detector = UltralyticsDetector(
        args.weights,
        class_config,
        confidence=args.confidence,
        config_dir=PROJECT_ROOT / "runtime_data" / "ultralytics",
        device=args.device,
        require_cuda=args.device != "cpu",
    )
    args.output.mkdir(parents=True, exist_ok=True)
    pipeline = InspectionPipeline(
        detector,
        args.output / "processed",
        module_registry=build_module_registry_from_config(
            module_config, PROJECT_ROOT
        ),
    )
    report: dict[str, object] = {
        "weights": str(args.weights.resolve()),
        "classes": {
            str(key): value for key, value in detector.model.names.items()
        },
        "device": args.device,
        "samples": [],
    }
    for module_id, directory in MODULE_SAMPLES.items():
        sources = sorted(
            path for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        )
        for index, source in enumerate(sources):
            metadata = CaptureMetadata.from_mapping(
                {
                    "capture_id": f"validation-{module_id}-{index}",
                    "capture_time": "2026-08-10T18:00:00+08:00",
                    "station_id": "manual",
                    "camera_id": "validation",
                    "robot_pose": {},
                    "images": [source.name],
                }
            )
            result = pipeline.process(metadata, [source])
            if module_id != "belt_number" or result.modules["visual_sequence"].get("next_phase") == "facility":
                break
        else:
            raise RuntimeError(f"{directory} 无可用验证样本或未确认编号牌 5")
        evidence = args.output / f"{module_id}.jpg"
        with Image.open(str(result.annotated_image)) as annotated:
            annotated.convert("RGB").save(evidence, quality=90)
        report["samples"].append(
            {
                "module": module_id,
                "source": str(source.resolve()),
                "evidence": str(evidence.resolve()),
                "objects": result.objects,
                "modules": result.modules,
            }
        )
    report_path = args.output / "validation.json"
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
