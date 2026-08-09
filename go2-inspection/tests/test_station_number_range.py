from __future__ import annotations

import unittest

from app.station_numbers import is_allowed_station_number


class StationNumberRangeTests(unittest.TestCase):
    def test_station_range_includes_sixteen(self) -> None:
        self.assertTrue(is_allowed_station_number(1))
        self.assertTrue(is_allowed_station_number(10))
        self.assertTrue(is_allowed_station_number(11))
        self.assertTrue(is_allowed_station_number(16))
        self.assertFalse(is_allowed_station_number(0))
        self.assertFalse(is_allowed_station_number(17))
        self.assertFalse(is_allowed_station_number(True))


if __name__ == "__main__":
    unittest.main()
