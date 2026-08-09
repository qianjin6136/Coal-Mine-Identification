from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from app.errors import ValidationError
from app.runtime_settings import RuntimeSettingsManager, build_runtime_defaults


def _defaults() -> dict:
    return build_runtime_defaults(
        detector_confidence=0.35,
        fusion_iou=0.45,
        detector_mode="noop",
        module_config={
            "digital_meter": {"minimum_frame_confidence": 0.55},
            "coal_presence": {"abnormal_station_numbers": []},
        },
    )


class RuntimeSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_abnormal_numbers_are_deduplicated_sorted_and_persisted(self) -> None:
        path = self.root / "runtime_settings.json"
        manager = RuntimeSettingsManager(path, _defaults())

        updated = manager.update(
            {"coal_presence": {"abnormal_station_numbers": [16, 2, 11, 2]}}
        )

        self.assertEqual(
            updated["coal_presence"]["abnormal_station_numbers"], [2, 11, 16]
        )
        persisted = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(
            persisted["coal_presence"]["abnormal_station_numbers"], [2, 11, 16]
        )

    def test_invalid_abnormal_station_numbers_are_rejected(self) -> None:
        manager = RuntimeSettingsManager(self.root / "settings.json", _defaults())
        for value in ([0], [17], [1.0], [True], "1,2"):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                manager.update(
                    {"coal_presence": {"abnormal_station_numbers": value}}
                )

    def test_legacy_settings_file_is_migrated_in_memory(self) -> None:
        path = self.root / "runtime_settings.json"
        legacy = _defaults()
        legacy.pop("coal_presence")
        path.write_text(json.dumps(legacy), encoding="utf-8")

        manager = RuntimeSettingsManager(path, _defaults())

        self.assertEqual(
            manager.snapshot()["coal_presence"],
            {"abnormal_station_numbers": []},
        )

    def test_reset_clears_abnormal_numbers(self) -> None:
        manager = RuntimeSettingsManager(self.root / "settings.json", _defaults())
        manager.update({"coal_presence": {"abnormal_station_numbers": [1, 16]}})

        restored = manager.reset()

        self.assertEqual(
            restored["coal_presence"]["abnormal_station_numbers"], []
        )


if __name__ == "__main__":
    unittest.main()
