"""用带标签编号牌样本评估已保存模型，并输出逐图结果。"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.modules.station_number_model import (
    StationNumberRecognizer,
    StationNumberTemplateModel,
    load_station_number_samples,
)

if __package__:
    from . import training_common
else:
    try:
        from scripts import training_common
    except ImportError:
        import training_common


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    training_common.add_sample_model_args(
        parser,
        samples_default=training_common.DEFAULT_STATION_NUMBER_SAMPLES,
        model_default=training_common.DEFAULT_STATION_NUMBER_MODEL,
    )
    parser.add_argument(
        "--minimum-confidence",
        type=float,
        default=training_common.DEFAULT_STATION_NUMBER_MIN_CONFIDENCE,
    )
    parser.add_argument("--detector-weights", type=Path)
    parser.add_argument("--detector-confidence", type=float, default=0.25)
    parser.add_argument("--device", default="0")
    parser.add_argument("--output", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    recognizer = StationNumberRecognizer(
        StationNumberTemplateModel.load(args.model),
        minimum_confidence=args.minimum_confidence,
    )
    samples = load_station_number_samples(args.samples)
    detector_rois = (
        _detect_station_rois(
            [path for _, path in samples],
            args.detector_weights,
            args.detector_confidence,
            args.device,
        )
        if args.detector_weights
        else None
    )
    rows = []
    correct = 0
    detected = 0
    for index, (expected, image_path) in enumerate(samples):
        roi_bbox = detector_rois[index] if detector_rois is not None else None
        if detector_rois is not None and roi_bbox is None:
            row = {
                "file": str(image_path),
                "expected": expected,
                "status": "unreadable",
                "number": None,
                "confidence": 0.0,
                "sign_bbox_xyxy": None,
                "reason": "station_marker_not_detected",
                "detector_bbox_xyxy": None,
                "correct": False,
            }
            rows.append(row)
            continue
        detected += int(roi_bbox is not None)
        result = recognizer.read(image_path, roi_bbox_xyxy=roi_bbox)
        row = {
            "file": str(image_path),
            "expected": expected,
            **result.to_dict(),
            "detector_bbox_xyxy": roi_bbox,
        }
        row["correct"] = result.status == "confirmed" and result.number == expected
        correct += int(row["correct"])
        rows.append(row)
    report = {
        "samples": len(rows),
        "correct": correct,
        "accuracy": correct / len(rows) if rows else 0.0,
        "detector_weights": (
            str(args.detector_weights.resolve()) if args.detector_weights else None
        ),
        "detector_confidence": (
            args.detector_confidence if args.detector_weights else None
        ),
        "detected": detected if detector_rois is not None else None,
        "detection_recall": (
            detected / len(rows) if detector_rois is not None and rows else None
        ),
        "results": rows,
    }
    if args.output:
        training_common.write_json_report(args.output, report)
        print(
            json.dumps(
                {key: value for key, value in report.items() if key != "results"},
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))


def _detect_station_rois(
    image_paths: list[Path],
    weights: Path,
    confidence: float,
    device: str,
) -> list[list[float] | None]:
    YOLO = training_common.load_yolo_class(
        config_dir=(PROJECT_ROOT / "runtime_data" / "ultralytics").resolve(),
        missing_message="ultralytics is required when --detector-weights is used",
    )
    model = YOLO(str(weights))
    predictions = model.predict(
        source=[str(path) for path in image_paths],
        conf=confidence,
        device=device,
        verbose=False,
        stream=True,
    )
    rois: list[list[float] | None] = []
    for result in predictions:
        candidates = [
            (float(box.conf[0].item()), box.xyxy[0].tolist())
            for box in result.boxes
        ]
        rois.append(max(candidates, key=lambda item: item[0])[1] if candidates else None)
    if len(rois) != len(image_paths):
        raise SystemExit(
            "detector result count does not match station-number sample count"
        )
    return rois


if __name__ == "__main__":
    main()
