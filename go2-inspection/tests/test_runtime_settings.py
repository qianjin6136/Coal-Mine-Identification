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
        },
    )


class RuntimeSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_current_schema_does_not_expose_coal_settings(self) -> None:
        path = self.root / "runtime_settings.json"
        manager = RuntimeSettingsManager(path, _defaults())

        self.assertNotIn("coal_presence", manager.snapshot())
        self.assertNotIn("coal_presence", manager.snapshot()["modules"])

    def test_coal_settings_patch_is_rejected(self) -> None:
        manager = RuntimeSettingsManager(self.root / "settings.json", _defaults())
        with self.assertRaises(ValidationError):
            manager.update(
                {"coal_presence": {"abnormal_station_numbers": [2, 11]}}
            )

    def test_legacy_coal_settings_are_removed_and_persisted(self) -> None:
        path = self.root / "runtime_settings.json"
        legacy = _defaults()
        legacy["coal_presence"] = {"abnormal_station_numbers": [2, 11]}
        legacy["modules"]["coal_presence"] = True
        path.write_text(json.dumps(legacy), encoding="utf-8")

        manager = RuntimeSettingsManager(path, _defaults())

        self.assertNotIn("coal_presence", manager.snapshot())
        self.assertNotIn("coal_presence", manager.snapshot()["modules"])
        persisted = json.loads(path.read_text(encoding="utf-8"))
        self.assertNotIn("coal_presence", persisted)
        self.assertNotIn("coal_presence", persisted["modules"])

    def test_reset_restores_current_schema(self) -> None:
        manager = RuntimeSettingsManager(self.root / "settings.json", _defaults())
        manager.update({"detector": {"confidence": 0.8}})

        restored = manager.reset()

        self.assertEqual(restored, _defaults())


if __name__ == "__main__":
    unittest.main()
