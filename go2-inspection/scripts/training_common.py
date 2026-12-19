"""训练与评估脚本共享的默认路径、公共参数、报告写入及 YOLO 延迟加载工具。"""

from __future__ import annotations

import argparse
from collections.abc import Collection, Mapping
import json
import os
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_STATION_NUMBER_SAMPLES = (
    PROJECT_ROOT / "configs" / "station_number_samples_v2.json"
)
DEFAULT_STATION_NUMBER_MODEL = (
    PROJECT_ROOT / "runtime_data" / "models" / "station_number_templates_v2.npz"
)
DEFAULT_STATION_NUMBER_REPORT = (
    PROJECT_ROOT / "runtime_data" / "station_number" / "training_metrics_v2.json"
)
DEFAULT_STATION_NUMBER_MIN_CONFIDENCE = 0.46

DEFAULT_DIGITAL_METER_SAMPLES = (
    PROJECT_ROOT / "configs" / "digital_meter_samples.json"
)
DEFAULT_DIGITAL_METER_MODEL = (
    PROJECT_ROOT / "runtime_data" / "models" / "digital_meter_templates_v2.npz"
)
DEFAULT_DIGITAL_METER_REPORT = (
    PROJECT_ROOT / "runtime_data" / "digital_meter" / "training_metrics_v2.json"
)
DEFAULT_DIGITAL_METER_MIN_CONFIDENCE = 0.55

DEFAULT_DETECTOR_WEIGHTS = PROJECT_ROOT / "models" / "base" / "yolo26n.pt"
DEFAULT_DETECTOR_YOLO_CONFIG_DIR = PROJECT_ROOT / "data"
DEFAULT_ULTRALYTICS_MISSING_MESSAGE = (
    "ultralytics 未安装；请先安装项目 vision 依赖。"
)


def add_sample_model_args(
    parser: argparse.ArgumentParser,
    *,
    samples_default: Path,
    model_default: Path,
    report_default: Path | None = None,
) -> None:
    """添加模板类训练/评估脚本共用的样本、模型及可选报告路径参数。"""
    parser.add_argument("--samples", type=Path, default=samples_default)
    parser.add_argument("--model", type=Path, default=model_default)
    if report_default is not None:
        parser.add_argument("--report", type=Path, default=report_default)


def add_detector_common_args(
    parser: argparse.ArgumentParser,
    *,
    include_workers: bool = False,
) -> None:
    """添加检测模型训练与评估共用的尺寸、批大小、可选 workers 及设备参数。"""
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    if include_workers:
        parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--device", default=None)


def write_json_report(path: Path, payload: Mapping[str, Any]) -> str:
    """将指标或评估结果写入 UTF-8 格式化 JSON 文件，并返回不含尾随换行的文本。"""
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered + "\n", encoding="utf-8")
    return rendered


def write_training_report_and_print_summary(
    *,
    model_path: Path,
    report_path: Path,
    metrics: Mapping[str, Any],
    excluded_summary_keys: Collection[str] = (),
) -> dict[str, Any]:
    """保存完整训练指标 JSON，并在标准输出打印过滤明细字段后的摘要 JSON。"""
    write_json_report(report_path, metrics)
    excluded = set(excluded_summary_keys)
    summary: dict[str, Any] = {
        "model": str(model_path.resolve()),
        "report": str(report_path.resolve()),
        **{
            key: value
            for key, value in metrics.items()
            if key not in excluded
        },
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def load_yolo_class(
    *,
    config_dir: Path = DEFAULT_DETECTOR_YOLO_CONFIG_DIR,
    missing_message: str = DEFAULT_ULTRALYTICS_MISSING_MESSAGE,
) -> Any:
    """初始化 YOLO_CONFIG_DIR 后延迟导入并返回 ultralytics.YOLO。"""
    # Ultralytics 会在 YOLO_CONFIG_DIR 下再创建自己的 Ultralytics 子目录。
    config_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("YOLO_CONFIG_DIR", str(config_dir))
    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise SystemExit(missing_message) from exc
    return YOLO
