"""Tests for resource storage using isolated temporary SQLite databases."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
import types


# db.py imports Streamlit only for cache decorators; the DB unit tests run
# without installing or requiring Streamlit.
if "streamlit" not in sys.modules:
    streamlit_stub = types.ModuleType("streamlit")

    def _cache_data(*args, **kwargs):
        def decorate(func):
            func.clear = lambda: None
            return func
        return decorate

    streamlit_stub.cache_data = _cache_data
    sys.modules["streamlit"] = streamlit_stub

import db


class ResourceDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_file = Path(self.tempdir.name) / "isolated.db"
        self.path_patch = patch.object(db, "DB_PATH", self.db_file)
        self.path_patch.start()
        db.init_db()
        db.upsert_premises({"object_id": "office-1", "name": "Test office"})

    def tearDown(self):
        self.path_patch.stop()
        self.tempdir.cleanup()

    def test_init_creates_resource_tables_and_preserves_heat_tables(self):
        with db.connection() as conn:
            names = {r["name"] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )}
        self.assertTrue({"premises", "readings", "weather", "electricity_equipment",
                         "electricity_readings", "water_readings"} <= names)
        db.save_reading({"object_id": "office-1", "period": "2026-01",
                         "actual_gcal": 1.25})
        self.assertEqual(db.get_reading("office-1", "2026-01")["actual_gcal"], 1.25)

    def test_equipment_save_and_read(self):
        appliances = [{"name": "PC", "power_w": 120, "quantity": 2,
                       "hours_per_day": 8, "load_factor": 0.7}]
        db.save_electricity_equipment("office-1", appliances)
        rows = db.get_electricity_equipment("office-1")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "PC")
        self.assertEqual(rows[0]["active"], 1)
        self.assertEqual(db.get_electricity_equipment("office-1")[0]["power_w"], 120)

    def test_electricity_reading_meters_snapshot_and_upsert(self):
        record = self.electricity_record(meter_start=100, meter_end=124.5)
        db.save_electricity_reading(record)
        saved = db.get_electricity_reading("office-1", "2026-02")
        self.assertEqual(saved["actual_kwh"], 24.5)
        self.assertEqual(json.loads(saved["appliances_json"]), record["appliances"])
        record.update(meter_start=100, meter_end=130, note="corrected")
        db.save_electricity_reading(record)
        self.assertEqual(db.get_electricity_reading("office-1", "2026-02")["actual_kwh"], 30)
        self.assertEqual(len(db.get_all_electricity_readings()), 1)

    def test_electricity_without_meter_is_null_not_estimate(self):
        record = self.electricity_record(meter_start=None, meter_end=None)
        db.save_electricity_reading(record)
        self.assertIsNone(db.get_electricity_reading("office-1", "2026-02")["actual_kwh"])

    def test_water_reading_meters_and_upsert(self):
        record = self.water_record(meter_start=10.2, meter_end=12.7)
        db.save_water_reading(record)
        saved = db.get_water_reading("office-1", "2026-02")
        self.assertAlmostEqual(saved["actual_m3"], 2.5)
        record.update(meter_end=13.2)
        db.save_water_reading(record)
        self.assertAlmostEqual(db.get_water_reading("office-1", "2026-02")["actual_m3"], 3)
        self.assertEqual(len(db.get_all_water_readings()), 1)

    def test_water_without_meter_is_null(self):
        db.save_water_reading(self.water_record())
        self.assertIsNone(db.get_water_reading("office-1", "2026-02")["actual_m3"])

    def test_invalid_meter_readings_rejected(self):
        with self.assertRaisesRegex(ValueError, "meter_end"):
            db.save_electricity_reading(self.electricity_record(meter_start=4, meter_end=3))
        with self.assertRaisesRegex(ValueError, "meter_start"):
            db.save_water_reading(self.water_record(meter_start=-1, meter_end=2))

    def test_nonexistent_object_and_invalid_period_rejected(self):
        with self.assertRaisesRegex(ValueError, "object_id"):
            db.save_electricity_equipment("missing", [])
        bad_period = self.electricity_record()
        bad_period["period"] = "2026-13"
        with self.assertRaisesRegex(ValueError, "period"):
            db.save_electricity_reading(bad_period)
        water = self.water_record()
        water["object_id"] = "missing"
        with self.assertRaisesRegex(ValueError, "object_id"):
            db.save_water_reading(water)

    @staticmethod
    def electricity_record(meter_start=None, meter_end=None):
        return {
            "object_id": "office-1", "period": "2026-02", "days": 28,
            "appliances": [{"name": "PC", "power_w": 100, "quantity": 1,
                            "hours_per_day": 2, "load_factor": 0.5}],
            "meter_start": meter_start, "meter_end": meter_end,
            "estimated_kwh": 2.8, "tariff_per_kwh": 6.5,
            "estimated_cost": 18.2, "note": None,
        }

    @staticmethod
    def water_record(meter_start=None, meter_end=None):
        return {
            "object_id": "office-1", "period": "2026-02",
            "visitors_per_day": 20, "employees": 4, "working_days": 20,
            "liters_per_visitor": 2, "liters_per_employee_day": 15,
            "cleaning_count": 10, "liters_per_cleaning": 100,
            "tariff_per_m3": 50, "meter_start": meter_start,
            "meter_end": meter_end, "estimated_m3": 2.5,
            "estimated_cost": 125, "visitor_consumption_m3": 0.8,
            "employee_consumption_m3": 1.2,
            "cleaning_consumption_m3": 1.0, "note": None,
        }


if __name__ == "__main__":
    unittest.main()
