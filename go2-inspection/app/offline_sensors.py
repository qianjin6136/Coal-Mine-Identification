"""采集文件的气体及热像解析和归档。"""
from __future__ import annotations

import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path
import shutil
from typing import Any, Mapping

from PIL import Image

from .errors import ValidationError
from .gas_analysis import normalize_overall_gas_status
from .offline_preflight import (
    OfflinePreflight, _CHINA_TIMEZONE, _THERMAL_NAME_RE, _CHINESE_GAS_FIELDS,
)
from .storage import validate_image_bytes
from .thermal_analysis import THERMAL_STATS_METADATA_KEY, parse_thermal_stats

_GAS_CHANNELS = ("ch4", "o2", "co", "h2s")
_CHINESE_GAS_VALUES = {
    "ch4": ("CH4(%LEL)", "%LEL"),
    "o2": ("O2(%VOL)", "%VOL"),
    "co": ("CO(ppm)", "ppm"),
    "h2s": ("H2S(ppm)", "ppm"),
}


class SensorArchive(OfflinePreflight):
    def _archive_sensors(self, batch_id: str, source: Path) -> None:
        archive_root = self.repository.imported_batches_root / batch_id
        gas_samples, gas_diagnostics = self._load_gas_samples(
            source / "gas", archive_root / "gas"
        )
        thermal_samples, thermal_diagnostics = self._load_thermal_samples(
            source / "thermal", archive_root / "thermal"
        )
        diagnostics = [*gas_diagnostics, *thermal_diagnostics]
        samples = [*gas_samples.values(), *thermal_samples.values()]
        samples.sort(
            key=lambda sample: (
                str(sample.get("captured_at") or ""),
                str(sample.get("sample_key") or ""),
            )
        )
        self._run_db_operation(
            f"replace_sensor_samples({batch_id})",
            lambda: self.repository.replace_sensor_samples(
                batch_id,
                samples,
                gas_row_count=len(gas_samples),
                thermal_frame_count=len(thermal_samples),
                diagnostics=diagnostics,
            ),
        )

    def _load_gas_samples(
        self, source_root: Path, archive_root: Path
    ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
        samples: dict[str, dict[str, Any]] = {}
        diagnostics: list[dict[str, Any]] = []
        csv_paths = sorted(source_root.rglob("*.csv"))
        if not csv_paths:
            diagnostics.append(
                {"scope": "gas", "level": "warning", "message": "no gas CSV files"}
            )
        for source_path in csv_paths:
            relative = source_path.relative_to(source_root)
            self._assert_within(
                source_path.resolve(), source_root, "gas file escapes batch"
            )
            destination = archive_root / relative
            self._copy_atomic(source_path, destination)
            try:
                with source_path.open("r", encoding="utf-8-sig", newline="") as stream:
                    reader = csv.DictReader(stream)
                    if reader.fieldnames != _CHINESE_GAS_FIELDS:
                        raise ValidationError(
                            f"invalid gas CSV header: {source_path.name}"
                        )
                    for row_number, row in enumerate(reader, start=2):
                        try:
                            sample = self._normalize_gas_row(row)
                            key = str(sample["sample_key"])
                            if key in samples:
                                raise ValidationError(f"duplicate sensor sample: {key}")
                            samples[key] = sample
                        except Exception as exc:
                            diagnostics.append(
                                {
                                    "scope": "gas",
                                    "level": "error",
                                    "path": relative.as_posix(),
                                    "row": row_number,
                                    "message": str(exc),
                                }
                            )
            except Exception as exc:
                diagnostics.append(
                    {
                        "scope": "gas",
                        "level": "error",
                        "path": relative.as_posix(),
                        "message": str(exc),
                    }
                )
        return samples, diagnostics

    @staticmethod
    def _normalize_gas_row(row: Mapping[str, Any]) -> dict[str, Any]:
        original_row = dict(row)
        if list(original_row) != _CHINESE_GAS_FIELDS:
            raise ValidationError("gas row must use the current Chinese seven-column schema")
        status = str(row.get("状态", "")).strip()
        overall_status = normalize_overall_gas_status(status)
        translated: dict[str, Any] = {
            "timestamp": row.get("时间", ""),
            "sample_id": row.get("编号", ""),
            "error": "" if status in ("", "正常") else status,
        }
        for channel, (value_field, unit) in _CHINESE_GAS_VALUES.items():
            translated[f"{channel}_value"] = row.get(value_field, "")
            translated[f"{channel}_unit"] = unit
            translated[f"{channel}_status"] = None
        row = translated
        timestamp = str(row.get("timestamp", "")).strip()
        try:
            parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValidationError("gas timestamp must be ISO-8601") from exc
        sample_id = str(row.get("sample_id", "")).strip()
        if not sample_id.isdigit() or len(sample_id) > 12:
            raise ValidationError("gas sample_id must be numeric")
        normalized_id = sample_id.zfill(6)
        result: dict[str, Any] = {
            "sample_key": f"gas_{parsed:%Y%m%d_%H%M%S_%f}_{normalized_id}",
            "sample_type": "gas",
            "captured_at": timestamp,
            "sample_id": normalized_id,
            "gas_overall_status": overall_status,
            "gas_error": str(row.get("error", "")).strip() or None,
            "raw_row_json": json.dumps(original_row, ensure_ascii=False),
        }
        for channel in _GAS_CHANNELS:
            raw_value = str(row.get(f"{channel}_value", "")).strip()
            value: float | None = None
            if raw_value:
                try:
                    value = float(Decimal(raw_value))
                except (InvalidOperation, ValueError) as exc:
                    raise ValidationError(
                        f"{channel}_value must be numeric or blank"
                    ) from exc
                if not math.isfinite(value):
                    raise ValidationError(f"{channel}_value must be finite")
            result[f"{channel}_value"] = value
            result[f"{channel}_unit"] = (
                str(row.get(f"{channel}_unit", "")).strip() or None
            )
            raw_status = row.get(f"{channel}_status")
            result[f"{channel}_status"] = (
                str(raw_status).strip() if raw_status not in (None, "") else None
            )
        return result

    def _load_thermal_samples(
        self, source_root: Path, archive_root: Path
    ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
        samples: dict[str, dict[str, Any]] = {}
        diagnostics: list[dict[str, Any]] = []
        png_paths = sorted(source_root.rglob("*.png"))
        if not png_paths:
            diagnostics.append(
                {"scope": "thermal", "level": "warning", "message": "no thermal PNG files"}
            )
        for source_path in png_paths:
            relative = source_path.relative_to(source_root)
            self._assert_within(
                source_path.resolve(), source_root, "thermal file escapes batch"
            )
            match = _THERMAL_NAME_RE.fullmatch(source_path.name)
            if match is None:
                diagnostics.append(
                    {
                        "scope": "thermal",
                        "level": "error",
                        "path": relative.as_posix(),
                        "message": "invalid thermal file name",
                    }
                )
                continue
            try:
                payload = source_path.read_bytes()
                validate_image_bytes(payload, self.inspection_service.max_image_bytes)
                sample_id = match.group("sample")
                microsecond = match.group("microsecond")
                filename_timestamp = datetime.strptime(
                    match.group("date")
                    + match.group("time")
                    + microsecond,
                    "%Y%m%d%H%M%S%f",
                ).replace(tzinfo=_CHINA_TIMEZONE)
                stats = None
                metadata_status = "valid"
                metadata_error: str | None = None
                with Image.open(source_path) as image:
                    if image.format != "PNG":
                        raise ValidationError("thermal file must be PNG")
                    try:
                        stats = parse_thermal_stats(
                            image.info.get(THERMAL_STATS_METADATA_KEY),
                            expected_timestamp=filename_timestamp,
                            expected_sample_id=sample_id,
                        )
                    except ValidationError as exc:
                        metadata_error = str(exc)
                        metadata_status = (
                            "missing"
                            if metadata_error.startswith("missing ")
                            else "invalid"
                        )
                    image.verify()
                destination = archive_root / relative
                self._copy_atomic(source_path, destination)
                timestamp_key = (
                    f"{match.group('date')}_{match.group('time')}_{microsecond}"
                )
                sample_key = f"thermal_{timestamp_key}_{sample_id}"
                if sample_key in samples:
                    raise ValidationError(f"duplicate thermal sample: {sample_key}")
                if metadata_error:
                    diagnostics.append(
                        {
                            "scope": "thermal",
                            "level": "warning",
                            "path": relative.as_posix(),
                            "message": metadata_error,
                        }
                    )
                samples[sample_key] = {
                    "sample_key": sample_key,
                    "sample_type": "thermal",
                    "sample_id": sample_id,
                    "captured_at": (
                        stats.captured_at
                        if stats is not None
                        else filename_timestamp.isoformat(timespec="microseconds")
                    ),
                    "thermal_stored_path": str(destination),
                    "thermal_sha256": hashlib.sha256(payload).hexdigest(),
                    "thermal_minimum_c": (
                        stats.minimum_c if stats is not None else None
                    ),
                    "thermal_maximum_c": (
                        stats.maximum_c if stats is not None else None
                    ),
                    "thermal_average_c": (
                        stats.average_c if stats is not None else None
                    ),
                    "thermal_metadata_status": metadata_status,
                }
            except Exception as exc:
                diagnostics.append(
                    {
                        "scope": "thermal",
                        "level": "error",
                        "path": relative.as_posix(),
                        "message": str(exc),
                    }
                )
        return samples, diagnostics

    @staticmethod
    def _copy_atomic(source: Path, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + ".tmp")
        try:
            shutil.copy2(source, temporary)
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
