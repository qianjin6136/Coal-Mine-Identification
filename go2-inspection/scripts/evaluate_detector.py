"""在冻结验证/测试集上运行 Ultralytics 指标评估并保存摘要。"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
from pathlib import Path
import sys
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if __package__:
    from . import training_common
else:
    try:
        from scripts import training_common
    except ImportError:
        import training_common


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("weights", type=Path)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--split", choices=("val", "test"), default="test")
    training_common.add_detector_common_args(parser)
    parser.add_argument("--output", type=Path, default=Path("evaluation_metrics.json"))
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    for path, name in ((args.weights, "weights"), (args.dataset, "dataset")):
        if not path.is_file():
            parser.error(f"{name} file not found: {path}")
    options: dict[str, Any] = {
        "data": str(args.dataset.resolve()),
        "split": args.split,
        "imgsz": args.imgsz,
        "batch": args.batch,
        "plots": True,
    }
    if args.device is not None:
        options["device"] = args.device
    if args.dry_run:
        print(
            json.dumps(
                {"weights": str(args.weights.resolve()), "validation": options},
                indent=2,
            )
        )
        return
    YOLO = training_common.load_yolo_class(config_dir=PROJECT_ROOT / "data")
    metrics = YOLO(str(args.weights.resolve())).val(**options)
    summary = {
        "weights": str(args.weights.resolve()),
        "dataset": str(args.dataset.resolve()),
        "split": args.split,
        "results_dict": {
            str(key): _json_value(value)
            for key, value in getattr(metrics, "results_dict", {}).items()
        },
        "save_dir": str(getattr(metrics, "save_dir", "")),
    }
    print(training_common.write_json_report(args.output, summary))


def _json_value(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return item()
        except (TypeError, ValueError):
            pass
    return str(value)


if __name__ == "__main__":
    main()
