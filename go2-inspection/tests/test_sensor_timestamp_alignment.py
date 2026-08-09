from __future__ import annotations

from datetime import datetime, timedelta, timezone
import csv
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from PIL import Image, PngImagePlugin

from app.offline_import import OfflineBatchManager, _THERMAL_NAME_RE
from app.storage import CaptureRepository
from app.thermal_analysis import analyze_thermal_samples, parse_thermal_stats


CHINA_TIMEZONE = timezone(timedelta(hours=8))


class SensorTimestampAlignmentTests(unittest.TestCase):
    def test_new_and_legacy_thermal_names_are_accepted(self) -> None:
        legacy = _THERMAL_NAME_RE.fullmatch(
            "thermal_20260810_120000_000007.png"
        )
        current = _THERMAL_NAME_RE.fullmatch(
            "thermal_20260810_120000_123456_000007.png"
        )

        self.assertIsNotNone(legacy)
        self.assertIsNotNone(current)
        assert legacy is not None and current is not None
        self.assertIsNone(legacy.group("microsecond"))
        self.assertEqual(current.group("microsecond"), "123456")
        self.assertEqual(current.group("sample"), "000007")

    def test_gas_sample_has_independent_type_prefixed_key(self) -> None:
        sample = OfflineBatchManager._normalize_gas_row(
            {
                "时间": "2026-08-10T12:00:00.654321+08:00",
                "编号": "2",
                "CH4(%LEL)": "1.2",
                "O2(%VOL)": "20.5",
                "CO(ppm)": "3",
                "H2S(ppm)": "0",
                "状态": "正常",
            }
        )

        self.assertEqual(sample["sample_type"], "gas")
        self.assertEqual(
            sample["sample_key"], "gas_20260810_120000_654321_000002"
        )

    def test_thermal_metadata_preserves_microseconds(self) -> None:
        timestamp = datetime(
            2026, 8, 10, 12, 0, 0, 123456, tzinfo=CHINA_TIMEZONE
        )
        stats = parse_thermal_stats(
            json.dumps(
                {
                    "schema_version": 1,
                    "captured_at": timestamp.isoformat(timespec="microseconds"),
                    "sample_id": 7,
                    "width": 32,
                    "height": 24,
                    "minimum_c": 20.0,
                    "maximum_c": 50.0,
                    "average_c": 30.0,
                }
            ),
            expected_timestamp=timestamp,
            expected_sample_id="000007",
        )

        self.assertEqual(
            stats.captured_at, "2026-08-10T12:00:00.123456+08:00"
        )

    def test_repository_migrates_existing_sensor_table(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = root / "inspection.db"
            connection = sqlite3.connect(database)
            try:
                connection.execute(
                    """
                    CREATE TABLE sensor_samples (
                        batch_id TEXT NOT NULL,
                        sample_key TEXT NOT NULL,
                        captured_at TEXT NOT NULL,
                        sample_id TEXT NOT NULL,
                        PRIMARY KEY(batch_id, sample_key)
                    )
                    """
                )
                connection.commit()
            finally:
                connection.close()

            CaptureRepository(database, root / "storage")

            connection = sqlite3.connect(database)
            try:
                columns = {
                    row[1]
                    for row in connection.execute("PRAGMA table_info(sensor_samples)")
                }
            finally:
                connection.close()
            self.assertIn("sample_type", columns)
            self.assertIn("visible_capture_id", columns)

    def test_direct_visible_link_wins_over_nearest_timestamp(self) -> None:
        linked_time = datetime(
            2026, 8, 10, 12, 0, 0, 123456, tzinfo=CHINA_TIMEZONE
        )
        linked_id = "color_20260810_120000_123456"
        samples = [
            {
                "sample_key": "thermal_20260810_120000_123456_000001",
                "captured_at": linked_time.isoformat(),
                "thermal_stored_path": "thermal.png",
                "thermal_maximum_c": 55.0,
                "thermal_metadata_status": "valid",
                "visible_capture_id": linked_id,
            }
        ]
        captures = [
            self._capture(linked_id, linked_time, 11, 0.8),
            self._capture(
                "color_other",
                linked_time + timedelta(microseconds=1),
                3,
                0.99,
            ),
        ]

        analysis = analyze_thermal_samples(samples, captures)

        self.assertEqual(analysis.events[0].station_number, 11)
        self.assertEqual(analysis.events[0].station_capture_id, linked_id)
        self.assertEqual(analysis.events[0].association_delta_seconds, 0.0)

    def test_archive_keeps_gas_and_thermal_as_independent_samples(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            for name in ("gas", "thermal", "visible"):
                (source / name).mkdir(parents=True)

            timestamp = datetime(
                2026, 8, 10, 12, 0, 0, 123456, tzinfo=CHINA_TIMEZONE
            )
            gas_path = source / "gas" / "gas_2026-08-10.csv"
            with gas_path.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(
                    [
                        "时间", "编号", "CH4(%LEL)", "O2(%VOL)",
                        "CO(ppm)", "H2S(ppm)", "状态",
                    ]
                )
                writer.writerow(
                    [timestamp.isoformat(), "000001", "1", "20", "2", "0", "正常"]
                )

            thermal_name = "thermal_20260810_120000_123456_000001.png"
            png_info = PngImagePlugin.PngInfo()
            png_info.add_text(
                "thermal_stats_v1",
                json.dumps(
                    {
                        "schema_version": 1,
                        "captured_at": timestamp.isoformat(timespec="microseconds"),
                        "sample_id": 1,
                        "width": 32,
                        "height": 24,
                        "minimum_c": 20.0,
                        "maximum_c": 40.0,
                        "average_c": 25.0,
                    }
                ),
            )
            Image.new("RGB", (2, 2)).save(
                source / "thermal" / thermal_name,
                format="PNG",
                pnginfo=png_info,
            )
            visible_id = "color_20260810_120000_123456"
            (source / "visible" / f"{visible_id}.jpg").write_bytes(b"\xff\xd8\xff")

            class Repository:
                imported_batches_root = root / "archive"

                def replace_sensor_samples(self, batch_id, samples, **kwargs):
                    self.samples = samples
                    self.diagnostics = kwargs["diagnostics"]

            repository = Repository()
            service = type("Service", (), {"max_image_bytes": 1024 * 1024})()
            manager = OfflineBatchManager(source, repository, service)

            manager._archive_sensors("batch", source)

            self.assertEqual(
                {sample["sample_type"] for sample in repository.samples},
                {"gas", "thermal"},
            )
            thermal = next(
                sample
                for sample in repository.samples
                if sample["sample_type"] == "thermal"
            )
            self.assertEqual(thermal["visible_capture_id"], visible_id)
            messages = {item["message"] for item in repository.diagnostics}
            self.assertNotIn("missing_gas_row", messages)
            self.assertNotIn("missing_thermal_frame", messages)

    @staticmethod
    def _capture(
        capture_id: str,
        captured_at: datetime,
        station_number: int,
        confidence: float,
    ) -> dict:
        return {
            "capture_id": capture_id,
            "capture_time": captured_at.isoformat(),
            "result": {
                "modules": {
                    "station_number": {
                        "status": "confirmed",
                        "number": station_number,
                        "confidence": confidence,
                    }
                }
            },
        }


if __name__ == "__main__":
    unittest.main()
