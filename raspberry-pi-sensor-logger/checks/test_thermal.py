from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from sensor_logger.thermal import (
    HEADER_HEIGHT,
    HEIGHT,
    THERMAL_STATS_METADATA_KEY,
    WIDTH,
    ThermalImageWriter,
    thermal_color,
)


def _quadrant_temperatures() -> list[float]:
    values = []
    for y in range(HEIGHT):
        for x in range(WIDTH):
            if y < HEIGHT // 2:
                values.append(0.0 if x < WIDTH // 2 else 10.0)
            else:
                values.append(20.0 if x < WIDTH // 2 else 30.0)
    return values


class ThermalWriterTests(unittest.TestCase):
    def test_writer_rotates_and_preserves_microsecond_metadata(self) -> None:
        timestamp = datetime(
            2026, 8, 9, 12, 34, 56, 123456, tzinfo=timezone.utc
        )
        with tempfile.TemporaryDirectory() as temporary:
            output_path = ThermalImageWriter(Path(temporary)).write(
                _quadrant_temperatures(), timestamp, 7
            )

            with Image.open(output_path) as image:
                self.assertEqual(image.size, (480, 704))

                # 原图四象限为 0/10/20/30°C。顺时针旋转后应为 20/0/30/10°C。
                self.assertEqual(
                    image.getpixel((120, HEADER_HEIGHT + 160)), thermal_color(2 / 3)
                )
                self.assertEqual(
                    image.getpixel((360, HEADER_HEIGHT + 160)), thermal_color(0)
                )
                self.assertEqual(
                    image.getpixel((120, HEADER_HEIGHT + 480)), thermal_color(1)
                )
                self.assertEqual(
                    image.getpixel((360, HEADER_HEIGHT + 480)), thermal_color(1 / 3)
                )

                self.assertEqual(
                    image.getpixel((0, HEADER_HEIGHT - 1)), (16, 24, 32)
                )
                self.assertNotEqual(
                    image.getpixel((0, HEADER_HEIGHT)), (16, 24, 32)
                )

                metadata = json.loads(image.info[THERMAL_STATS_METADATA_KEY])

            self.assertEqual(
                metadata,
                {
                    "schema_version": 1,
                    "captured_at": "2026-08-09T12:34:56.123456+00:00",
                    "sample_id": 7,
                    "width": 32,
                    "height": 24,
                    "minimum_c": 0.0,
                    "maximum_c": 30.0,
                    "average_c": 15.0,
                },
            )
            self.assertEqual(
                output_path.name,
                "thermal_20260809_123456_123456_000007.png",
            )
            self.assertFalse(output_path.with_suffix(".tmp").exists())


if __name__ == "__main__":
    unittest.main()
