"""实时巡检回归检查。使用临时数据库和模拟采集端，不操作现场设备。"""

from __future__ import annotations

import base64
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.errors import BatchStateConflictError, ReportNotReadyError, ValidationError
from app.factory import build_service
from app.patrol import Patrol


class PatrolChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        config = json.loads((ROOT / "configs/app.json").read_text(encoding="utf-8"))
        config.update(
            storage_root=str(root),
            database_path=str(root / "test.db"),
            dataset_inbox_path=str(root / "inbox"),
            sync={},
            report={},
        )
        config["detector"]["weights"] = str(root / "missing.pt")
        config["detector"]["backend"] = "ultralytics"
        settings = root / "app.json"
        settings.write_text(json.dumps(config), encoding="utf-8")
        self.service = build_service(str(settings))
        self.worker = Patrol(self.service)
        self.store = self.worker.store
        self.recording = False
        self.second = 0
        buf = BytesIO()
        Image.new("RGB", (64, 48), "gray").save(buf, format="PNG")
        self.image = base64.b64encode(buf.getvalue()).decode()
        source = patch("app.patrol.read_sample", side_effect=self.snapshot)
        source.start()
        self.addCleanup(source.stop)

    def snapshot(self, channel):
        stamp = f"2026-12-20T10:00:{self.second:02d}+08:00"
        return dict(
            recording=self.recording,
            images=dict(
                image=self.image, maximum_c=42.5, times=dict.fromkeys(["rgb1", "rgb2", "thermal"], stamp)
            ),
            gas={
                "time": stamp,
                "readings": {c: {"value": "1", "status": "normal"} for c in ("ch4", "o2", "co", "h2s")},
            },
        )

    def begin(self):
        self.worker.tick()
        self.assertEqual(self.store.history(), [])
        self.recording = True
        self.worker.tick()
        self.assertEqual(self.store.route()["capture_total"], 0)
        self.second += 1
        self.worker.tick()
        return self.worker.active

    def test_preview_duplicates_stop_restart(self):
        key = self.begin()
        status = self.worker.status()
        self.assertEqual(status["route"]["capture_total"], 2)
        self.assertEqual(status["route"]["thermal_frame_count"], 1)
        self.assertEqual(status["route"]["gas_row_count"], 1)
        self.assertEqual(status["latest"]["rgb1"]["mode"], "noop")
        self.assertIn("仅记录", status["latest"]["rgb1"]["summary"])
        self.assertTrue(self.service.get_runtime_settings()["inference"]["last_error"])
        for _ in range(6):
            self.worker.request_frame("rgb1")
            self.worker.tick()
        self.assertEqual(self.store.route()["capture_total"], 2)
        with self.assertRaises(BatchStateConflictError):
            self.service.delete_offline_batch(key)
        self.recording = False
        self.worker.tick()
        self.assertEqual(self.store.route(key)["status"], "completed")
        self.recording = True
        self.worker.tick()
        self.assertNotEqual(self.worker.active, key)
        self.assertEqual(self.store.route()["capture_total"], 0)
        self.store.finish(interrupted=True)
        self.assertEqual(self.store.route()["status"], "completed_with_errors")

    def test_restart_during_status_query(self):
        previous = self.begin()
        self.worker.transition(False)
        lookup = self.store.route

        def switch_after_read():
            route = lookup()
            self.worker.transition(True)
            return route

        with patch.object(self.store, "route", side_effect=switch_after_read):
            status = self.worker.status()
        self.assertEqual(status["route"]["batch_id"], previous)
        self.assertFalse(status["recording"])
        new_status = self.worker.status()
        self.assertTrue(new_status["recording"])
        self.assertEqual(new_status["latest"], {})

    def test_review_report_and_reprocessing(self):
        key = self.begin()
        uid = self.store.frames(key, camera="rgb2")[0]["capture_id"]
        first = self.store.route()["gas"]["sample_key"]
        self.second += 1
        self.worker.tick()
        self.recording = False
        self.worker.tick()
        with self.assertRaises(ValidationError):
            self.service.confirm_offline_batch_report(key)
        self.store.update(key, "team", 1, team="回归测试")
        with self.assertRaises(ValidationError):
            self.store.update(key, "receipt", 3, note="复核", evidence="unknown")
        with self.assertRaises(ValidationError):
            self.store.update(key, "receipt", 2, note="复核", sample="unknown")
        for n in range(1, 7):
            self.store.update(
                key,
                "receipt",
                n,
                note="<核实>",
                evidence=uid if n == 3 else "",
                sample={2: first, 5: self.store.route()["thermal"]["sample_key"]}.get(n, ""),
            )
        self.assertEqual(self.store.route()["receipts"]["2"]["sample"]["sample_key"], first)
        self.service.confirm_offline_batch_report(key)
        self.service.correct_capture(
            uid,
            dict(
                operator="检查",
                objects=[
                    dict(type="crack", confidence=0.83, bbox_xyxy=[2, 2, 18, 20], **{"class": "crack"})
                ],
            ),
        )
        self.assertEqual(self.worker.status()["candidates"]["3"]["capture_id"], uid)
        with self.assertRaises(ReportNotReadyError):
            self.service.generate_offline_batch_report(key)
        self.service.confirm_offline_batch_report(key)
        report = self.service.generate_offline_batch_report(key).decode()
        self.assertEqual(report.count("<section>"), 6)
        self.assertIn("&lt;核实&gt;", report)
        self.assertIn("83.0%", report)
        self.assertIn("42.5", report)
        self.assertEqual(len(self.service.generate_offline_batch_gas_log(key).splitlines()), 3)
        with patch.object(self.service.pipeline, "process", side_effect=RuntimeError("模拟故障")):
            with self.assertRaises(RuntimeError):
                self.service.reprocess_capture(uid)
        self.assertEqual(self.store.route()["capture_failed"], 1)
        self.service.reprocess_capture(uid)
        self.assertEqual(self.store.route()["capture_failed"], 0)
        self.assertEqual(self.worker.status()["candidates"], {})
        self.assertFalse(self.store.route()["report_confirmed_at"])


if __name__ == "__main__":
    unittest.main()
