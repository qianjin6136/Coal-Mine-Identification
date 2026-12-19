"""用带标签数字表样本评估已保存模型，并输出逐图结果。"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.image_io import read_bgr_image
from app.meters.digital_model import (
    DigitalMeterRecognizer,
    TemplateDigitModel,
    configured_digit_counts,
    expand_digital_sample_items,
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
        samples_default=training_common.DEFAULT_DIGITAL_METER_SAMPLES,
        model_default=training_common.DEFAULT_DIGITAL_METER_MODEL,
    )
    parser.add_argument(
        "--minimum-confidence",
        type=float,
        default=training_common.DEFAULT_DIGITAL_METER_MIN_CONFIDENCE,
    )
    parser.add_argument("--output", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    config = json.loads(args.samples.read_text(encoding="utf-8"))
    format_config = config["format"]
    recognizer = DigitalMeterRecognizer(
        TemplateDigitModel.load(args.model),
        digit_count=configured_digit_counts(format_config),
        decimal_places=int(format_config["decimal_places"]),
        allow_negative=bool(format_config.get("allow_negative", True)),
        minimum_confidence=args.minimum_confidence,
    )
    rows = []
    skipped = []
    correct = 0
    for sample in expand_digital_sample_items(config, PROJECT_ROOT):
        image_path = Path(sample["file"])
        if not image_path.is_absolute():
            image_path = (PROJECT_ROOT / image_path).resolve()
        image = read_bgr_image(image_path)
        skip_unreadable = bool(
            config.get("discovery", {}).get("skip_unreadable", False)
        )
        if image is None and skip_unreadable:
            skipped.append(str(image_path))
            continue
        result = recognizer.read_image(image)
        row = {
            "file": str(image_path),
            "expected": sample["text"],
            **result.to_dict(),
        }
        row["correct"] = result.raw_text == sample["text"]
        correct += int(row["correct"])
        rows.append(row)
    report = {
        "samples": len(rows),
        "correct": correct,
        "accuracy": correct / len(rows) if rows else 0.0,
        "skipped_unreadable_files": skipped,
        "results": rows,
    }
    if args.output:
        payload = training_common.write_json_report(args.output, report)
    else:
        payload = json.dumps(report, ensure_ascii=False, indent=2)
    print(payload)


if __name__ == "__main__":
    main()
