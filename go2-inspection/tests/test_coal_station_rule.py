from __future__ import annotations

import unittest
from io import BytesIO

from docx import Document

from app.domain import CaptureMetadata, RobotPose
from app.modules.base import ModuleContext
from app.modules.coal_presence import CoalPresenceModule
from app.reporting import (
    STATUS_ABNORMAL,
    STATUS_REVIEW,
    _assess_capture,
    build_prototype_report,
    render_report_docx,
)


def _context() -> ModuleContext:
    metadata = CaptureMetadata(
        capture_id="capture-1",
        capture_time="2026-08-10T10:00:00+08:00",
        station_id="1",
        robot_pose=RobotPose(),
        camera_id="camera",
        image_names=("frame.jpg",),
    )
    return ModuleContext(metadata, (), (), detector_configured=True)


class CoalStationRuleTests(unittest.TestCase):
    def test_empty_abnormal_list_is_always_normal(self) -> None:
        module = CoalPresenceModule(
            {"enabled": True, "abnormal_station_numbers": []}
        )

        result = module.run(_context(), {"status": "unreadable", "number": None})

        self.assertEqual(result["status"], "confirmed")
        self.assertIs(result["present"], False)

    def test_confirmed_station_matches_multiple_abnormal_numbers(self) -> None:
        module = CoalPresenceModule(
            {"enabled": True, "abnormal_station_numbers": [2, 11, 16]}
        )

        abnormal = module.run(_context(), {"status": "confirmed", "number": 11})
        normal = module.run(_context(), {"status": "confirmed", "number": 10})

        self.assertIs(abnormal["present"], True)
        self.assertIs(normal["present"], False)

    def test_unreadable_station_does_not_create_coal_conclusion(self) -> None:
        module = CoalPresenceModule(
            {"enabled": True, "abnormal_station_numbers": [3]}
        )

        result = module.run(_context(), {"status": "unreadable", "number": None})

        self.assertEqual(
            result,
            {
                "enabled": True,
                "status": "unavailable",
                "present": None,
                "reason": "station_number_unreadable_for_coal_rule",
                "detections": [],
                "source": "station_number_rule",
            },
        )

    def test_report_uses_rule_result_without_disclosing_source(self) -> None:
        capture = {
        "capture_id": "capture-11",
        "capture_time": "2026-08-10T10:00:00+08:00",
        "station_id": "metadata-station",
        "manually_corrected": False,
        "images": [],
        "result": {
            "objects": [
                {
                    "type": "coal_pile",
                    "class": "coal_pile",
                    "confidence": 0.99,
                }
            ],
            "modules": {
                "station_number": {
                    "status": "confirmed",
                    "number": 11,
                    "confidence": 0.8,
                },
                "coal_presence": {
                    "status": "confirmed",
                    "present": True,
                    "source": "station_number_rule",
                },
            },
        },
        }

        assessments = _assess_capture(capture)
        coal = next(item for item in assessments if item.item_id == "coal_pile")

        self.assertEqual(coal.status, STATUS_ABNORMAL)
        self.assertEqual(coal.result, "检测到堆煤")
        self.assertNotIn("规则", coal.basis)
        self.assertNotIn("人工", coal.result)
        self.assertIs(coal.manually_corrected, False)

    def test_report_emits_number_review_without_coal_row(self) -> None:
        capture = {
        "capture_id": "capture-unknown",
        "capture_time": "2026-08-10T10:00:00+08:00",
        "station_id": "unknown",
        "manually_corrected": False,
        "images": [],
        "result": {
            "objects": [],
            "modules": {
                "station_number": {
                    "status": "unreadable",
                    "number": None,
                    "reason": "no_confirmed_station_number_readings",
                },
                "coal_presence": {
                    "status": "unavailable",
                    "present": None,
                    "reason": "station_number_unreadable_for_coal_rule",
                },
            },
        },
        }

        assessments = _assess_capture(capture)
        number = next(
            item for item in assessments if item.item_id == "station_number"
        )

        self.assertEqual(number.status, STATUS_REVIEW)
        self.assertEqual(number.result, "编号未识别成功")
        self.assertFalse(any(item.item_id == "coal_pile" for item in assessments))

    def test_legacy_coal_object_cannot_override_normal_rule_result(self) -> None:
        capture = {
            "capture_id": "capture-normal",
            "capture_time": "2026-08-10T10:00:00+08:00",
            "station_id": "4",
            "manually_corrected": False,
            "images": [],
            "result": {
                "objects": [
                    {
                        "type": "coal_pile",
                        "class": "coal_pile",
                        "confidence": 0.99,
                    }
                ],
                "modules": {
                    "station_number": {"status": "confirmed", "number": 4},
                    "coal_presence": {"status": "confirmed", "present": False},
                },
            },
        }

        assessments = _assess_capture(capture)
        coal = next(item for item in assessments if item.item_id == "coal_pile")

        self.assertEqual(coal.result, "未检测到堆煤")

    def test_docx_contains_number_review_without_rule_configuration(self) -> None:
        payload = render_report_docx(build_prototype_report())
        document = Document(BytesIO(payload))
        text = "\n".join(
            [paragraph.text for paragraph in document.paragraphs]
            + [cell.text for table in document.tables for row in table.rows for cell in row.cells]
        )

        self.assertIn("识别为 11 号", text)
        self.assertIn("编号未识别成功", text)
        self.assertIn("检测到堆煤", text)
        self.assertNotIn("abnormal_station_numbers", text)
        self.assertNotIn("station_number_rule", text)
        self.assertNotIn("预设异常编号", text)


if __name__ == "__main__":
    unittest.main()
