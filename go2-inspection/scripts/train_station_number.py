"""训练编号牌模板分类器，并输出稳健性评估报告。"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.modules.station_number_model import train_station_number_model

if __package__:
    from . import training_common
else:
    try:
        from scripts import training_common
    except ImportError:
        import training_common

SUMMARY_EXCLUDED_KEYS = frozenset(
    {
        "samples_detail",
        "robustness_failures",
        "validation_samples_detail",
        "validation_failures",
        "validation_robustness_failures",
    }
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    training_common.add_sample_model_args(
        parser,
        samples_default=training_common.DEFAULT_STATION_NUMBER_SAMPLES,
        model_default=training_common.DEFAULT_STATION_NUMBER_MODEL,
        report_default=training_common.DEFAULT_STATION_NUMBER_REPORT,
    )
    parser.add_argument("--require-robustness-accuracy", type=float, default=0.95)
    parser.add_argument("--require-validation-accuracy", type=float, default=0.95)
    parser.add_argument(
        "--minimum-confidence",
        type=float,
        default=training_common.DEFAULT_STATION_NUMBER_MIN_CONFIDENCE,
    )
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    model, metrics = train_station_number_model(
        args.samples,
        validation_minimum_confidence=args.minimum_confidence,
    )
    model.save(args.model)
    training_common.write_training_report_and_print_summary(
        model_path=args.model,
        report_path=args.report,
        metrics=metrics,
        excluded_summary_keys=SUMMARY_EXCLUDED_KEYS,
    )
    if metrics["robustness_accuracy"] < args.require_robustness_accuracy:
        raise SystemExit(2)
    if (
        metrics["validation_accuracy"] is not None
        and metrics["validation_accuracy"] < args.require_validation_accuracy
    ):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
