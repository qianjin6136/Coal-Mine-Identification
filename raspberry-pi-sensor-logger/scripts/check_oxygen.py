"""用模拟读数检查 O₂ 的预览、CSV 与自动联动，不连接传感器或 GPIO。"""

import csv
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from sensor_logger.alarms import AlarmMonitor
from sensor_logger.live import LatestSamples
from sensor_logger.models import GasReading
from sensor_logger.service import GasLogger
from sensor_logger.storage import GasCsvWriter


class OxygenTests(unittest.TestCase):
    @patch("sensor_logger.alarms.LOGGER")
    def test_oxygen_levels(self, _logger):
        for concentration, expected, trigger in (
            ("19.7", None, False),
            ("19.5", None, False),
            ("19.4", "低氧预警", False),
            ("19.0", "低氧预警", False),
            ("18.9", "低氧报警", True),
        ):
            for status in ("normal", "low_alarm"):
                with self.subTest(concentration=concentration, status=status):
                    self.check_sample(concentration, status, expected, trigger)

    def check_sample(self, concentration, status, expected, trigger):
        sample = GasReading("o2", 2, Decimal(concentration), "%VOL", status)
        reader = Mock()
        reader.read_all.return_value = (
            GasReading("ch4", 1, Decimal(0), "%LEL", "normal"),
            sample,
            GasReading("co", 3, Decimal(0), "ppm", "normal"),
            GasReading("h2s", 4, Decimal(0), "ppm", "normal"),
        )
        with TemporaryDirectory() as tmp, patch("sensor_logger.alarms.request_control") as control:
            monitor = AlarmMonitor()
            logger = GasLogger(reader, GasCsvWriter(Path(tmp)), on_readings=monitor.gas)
            result = logger.capture(1, datetime.now().astimezone())
            if trigger:
                control.assert_called_once_with("/alarms/o2")
            else:
                control.assert_not_called()
            live = LatestSamples(5, 1)
            live.publish(result)
            oxygen = live.snapshot("snapshot")["gas"]["readings"]["o2"]
            self.assertEqual(oxygen["status"], status)
            with result.csv_path.open(encoding="utf-8-sig", newline="") as stream:
                saved = next(csv.DictReader(stream))["状态"]
            self.assertEqual("low_alarm" in saved, status == "low_alarm")
            for message in (oxygen["message"] or "", saved):
                self.assertEqual("传感器低报状态" in message, status == "low_alarm")
                self.assertEqual("低氧预警" in message, expected == "低氧预警")
                self.assertEqual("低氧报警" in message, expected == "低氧报警")
                if expected or status == "low_alarm":
                    self.assertIn(concentration, message)


if __name__ == "__main__":
    unittest.main()
