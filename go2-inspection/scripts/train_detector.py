"""配置化启动 Ultralytics 检测模型训练。"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
from pathlib import Path
import sys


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
    parser.add_argument("dataset", type=Path, help="dataset.yaml")
    parser.add_argument(
        "--weights",
        default=str(training_common.DEFAULT_DETECTOR_WEIGHTS),
    )
    parser.add_argument("--epochs", type=int, default=50)
    training_common.add_detector_common_args(parser, include_workers=True)
    parser.add_argument("--project", type=Path, default=Path("runs/detect"))
    parser.add_argument("--name", default="go2_baseline")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    dataset = args.dataset.resolve()
    if not dataset.is_file():
        parser.error(f"dataset file not found: {dataset}")
    if args.epochs <= 0 or args.imgsz <= 0 or args.batch == 0 or args.workers < 0:
        parser.error("epochs/imgsz must be positive, batch cannot be zero, and workers cannot be negative")
    options = {
        "data": str(dataset),
        "epochs": args.epochs,
        "imgsz": args.imgsz,
        "batch": args.batch,
        "workers": args.workers,
        "project": str(args.project.resolve()),
        "name": args.name,
        "plots": True,
        "save": True,
    }
    if args.device is not None:
        options["device"] = args.device
    if args.dry_run:
        print(json.dumps({"weights": args.weights, "train": options}, indent=2))
        return
    YOLO = training_common.load_yolo_class(config_dir=PROJECT_ROOT / "data")
    model = YOLO(args.weights)
    model.train(**options)


if __name__ == "__main__":
    main()
