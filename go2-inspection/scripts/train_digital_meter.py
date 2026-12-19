"""训练数字表逐位模板，并输出留一图片评估报告。"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.meters.digital_model import train_template_model

if __package__:
    from . import training_common
else:
    try:
        from scripts import training_common
    except ImportError:
        import training_common

SUMMARY_EXCLUDED_KEYS = frozenset({"samples_detail"})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    training_common.add_sample_model_args(
        parser,
        samples_default=training_common.DEFAULT_DIGITAL_METER_SAMPLES,
        model_default=training_common.DEFAULT_DIGITAL_METER_MODEL,
        report_default=training_common.DEFAULT_DIGITAL_METER_REPORT,
    )
    parser.add_argument(
        "--require-string-accuracy",
        type=float,
        default=0.80,
    )
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    model, metrics = train_template_model(args.samples)
    model.save(args.model)
    training_common.write_training_report_and_print_summary(
        model_path=args.model,
        report_path=args.report,
        metrics=metrics,
        excluded_summary_keys=SUMMARY_EXCLUDED_KEYS,
    )
    if (
        metrics["string_accuracy_leave_one_image_out"]
        < args.require_string_accuracy
    ):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
