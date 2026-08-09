from __future__ import annotations

from datetime import datetime, timezone
import json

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


def test_writer_rotates_only_heatmap_clockwise_and_preserves_metadata(
    tmp_path,
) -> None:
    timestamp = datetime(2026, 8, 9, 12, 34, 56, tzinfo=timezone.utc)
    output_path = ThermalImageWriter(tmp_path).write(
        _quadrant_temperatures(), timestamp, 7
    )

    with Image.open(output_path) as image:
        assert image.size == (480, 704)

        # 原图四象限为 0/10/20/30°C。顺时针旋转后应为 20/0/30/10°C，
        # 从而同时排除逆时针旋转和镜像。
        assert image.getpixel((120, HEADER_HEIGHT + 160)) == thermal_color(2 / 3)
        assert image.getpixel((360, HEADER_HEIGHT + 160)) == thermal_color(0)
        assert image.getpixel((120, HEADER_HEIGHT + 480)) == thermal_color(1)
        assert image.getpixel((360, HEADER_HEIGHT + 480)) == thermal_color(1 / 3)

        # 信息栏仍位于热图上方，没有随热图旋转。
        assert image.getpixel((0, HEADER_HEIGHT - 1)) == (16, 24, 32)
        assert image.getpixel((0, HEADER_HEIGHT)) != (16, 24, 32)

        metadata = json.loads(image.info[THERMAL_STATS_METADATA_KEY])

    assert metadata == {
        "schema_version": 1,
        "captured_at": "2026-08-09T12:34:56+00:00",
        "sample_id": 7,
        "width": 32,
        "height": 24,
        "minimum_c": 0.0,
        "maximum_c": 30.0,
        "average_c": 15.0,
    }
    assert not output_path.with_suffix(".tmp").exists()
