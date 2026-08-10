from __future__ import annotations

import csv
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from sensor_logger.cli import build_parser
from sensor_logger.models import GasReading
from sensor_logger.service import GasLogger, ImagePairLogger
from sensor_logger.storage import GasCsvWriter
from sensor_logger.thermal import FRAMES_PER_READING


class _GasReader:
    def read_all(self):
        return (
            GasReading("ch4", 1, Decimal("1.5"), status="normal"),
        )


class _CsvWriter:
    def __init__(self) -> None:
        self.timestamps = []

    def append(self, timestamp, sample_id, readings, errors=()):
        self.timestamps.append(timestamp)
        return Path("gas.csv")


class _ThermalCamera:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def read_frame(self):
        if self.error:
            raise self.error
        return [20.0]


class _ThermalWriter:
    def __init__(self) -> None:
        self.timestamps = []

    def write(self, frame, timestamp, sample_id):
        self.timestamps.append(timestamp)
        return Path("thermal.png")


class _VisibleLogger:
    def __init__(self) -> None:
        self.timestamps = []

    def capture(self, timestamp):
        self.timestamps.append(timestamp)
        return SimpleNamespace(
            package_path=Path("visible.jpg"),
            errors=(),
        )


class CaptureCoordinationTests(unittest.TestCase):
    def test_cli_defaults_and_legacy_interval_alias(self) -> None:
        parser = build_parser()
        defaults = parser.parse_args([])
        legacy = parser.parse_args(["--interval", "7"])

        self.assertEqual(defaults.gas_interval, 5.0)
        self.assertEqual(defaults.camera_interval, 1.0)
        self.assertEqual(legacy.gas_interval, 7.0)

    def test_gas_timestamp_is_independent_from_image_pair_timestamp(self) -> None:
        gas_timestamp = datetime(
            2026, 8, 10, 12, 0, 0, 100, tzinfo=timezone.utc
        )
        image_timestamp = datetime(
            2026, 8, 10, 12, 0, 0, 200, tzinfo=timezone.utc
        )
        csv_writer = _CsvWriter()
        thermal_writer = _ThermalWriter()
        visible_logger = _VisibleLogger()

        GasLogger(_GasReader(), csv_writer).capture(1, gas_timestamp)
        result = ImagePairLogger(
            _ThermalCamera(), thermal_writer, visible_logger
        ).capture(1, image_timestamp)

        self.assertEqual(csv_writer.timestamps, [gas_timestamp])
        self.assertEqual(thermal_writer.timestamps, [image_timestamp])
        self.assertEqual(visible_logger.timestamps, [image_timestamp])
        self.assertEqual(result.timestamp, image_timestamp)
        self.assertEqual(result.errors, ())

    def test_visible_capture_continues_when_thermal_fails(self) -> None:
        timestamp = datetime(2026, 8, 10, tzinfo=timezone.utc)
        visible_logger = _VisibleLogger()

        result = ImagePairLogger(
            _ThermalCamera(OSError("I2C offline")),
            _ThermalWriter(),
            visible_logger,
        ).capture(3, timestamp)

        self.assertIsNone(result.thermal_path)
        self.assertEqual(result.visible_path, Path("visible.jpg"))
        self.assertEqual(visible_logger.timestamps, [timestamp])
        self.assertIn("I2C offline", result.errors[0])

    def test_default_thermal_read_uses_one_frame(self) -> None:
        self.assertEqual(FRAMES_PER_READING, 1)

    def test_gas_csv_preserves_its_microsecond_timestamp(self) -> None:
        timestamp = datetime(
            2026, 8, 10, 12, 0, 0, 654321, tzinfo=timezone.utc
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = GasCsvWriter(Path(temporary)).append(
                timestamp,
                1,
                _GasReader().read_all(),
            )
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                row = next(csv.DictReader(stream))

        self.assertEqual(
            row["时间"], "2026-08-10T12:00:00.654321+00:00"
        )


if __name__ == "__main__":
    unittest.main()
