"""Тесты расчёта электричества на стандартном unittest."""

import unittest

from calculations.electricity import calculate_electricity


class ElectricityTests(unittest.TestCase):
    def test_calculates_multiple_appliances(self):
        result = calculate_electricity(
            [
                {"name": "Освещение", "power_w": 20, "quantity": 10,
                 "hours_per_day": 8, "load_factor": 1},
                {"name": "Компьютер", "power_w": 200, "quantity": 2,
                 "hours_per_day": 6, "load_factor": 0.5},
            ], days=22, tariff_per_kwh=6.5
        )
        self.assertEqual(result["total_kwh"], 61.6)
        self.assertEqual(result["estimated_cost"], 400.4)
        self.assertEqual(result["breakdown"], [
            {"name": "Освещение", "consumption_kwh": 35.2},
            {"name": "Компьютер", "consumption_kwh": 26.4},
        ])

    def test_empty_appliances_and_zero_period(self):
        self.assertEqual(calculate_electricity([], 30, 7), {
            "total_kwh": 0.0, "estimated_cost": 0.0, "breakdown": []
        })
        result = calculate_electricity(
            [{"name": "Нагрузка", "power_w": 100, "quantity": 1,
              "hours_per_day": 5, "load_factor": 1}], 0, 7
        )
        self.assertEqual(result["total_kwh"], 0.0)
        self.assertEqual(result["estimated_cost"], 0.0)

    def test_zero_load_factor_and_zero_tariff(self):
        result = calculate_electricity(
            [{"name": "Отключён", "power_w": 500, "quantity": 1,
              "hours_per_day": 8, "load_factor": 0}], 30, 0
        )
        self.assertEqual(result["total_kwh"], 0.0)
        self.assertEqual(result["estimated_cost"], 0.0)

    def test_rounds_only_reported_results(self):
        result = calculate_electricity(
            [{"name": "A", "power_w": 1, "quantity": 1,
              "hours_per_day": 1, "load_factor": 1},
             {"name": "B", "power_w": 1, "quantity": 1,
              "hours_per_day": 1, "load_factor": 1}], 5, 1
        )
        self.assertEqual(result["total_kwh"], 0.01)

    def test_rejects_negative_values(self):
        base = {"name": "Прибор", "power_w": 1, "quantity": 1,
                "hours_per_day": 1, "load_factor": 1}
        for field in ("power_w", "quantity", "hours_per_day", "load_factor"):
            with self.subTest(field=field):
                bad = dict(base, **{field: -1})
                with self.assertRaisesRegex(ValueError, field):
                    calculate_electricity([bad], 1, 1)
        with self.assertRaisesRegex(ValueError, "days"):
            calculate_electricity([], -1, 1)
        with self.assertRaisesRegex(ValueError, "tariff_per_kwh"):
            calculate_electricity([], 1, -1)

    def test_rejects_load_factor_above_one(self):
        appliance = {"name": "Прибор", "power_w": 1, "quantity": 1,
                     "hours_per_day": 1, "load_factor": 1.01}
        with self.assertRaisesRegex(ValueError, "load_factor"):
            calculate_electricity([appliance], 1, 1)

    def test_rejects_missing_and_invalid_fields(self):
        with self.assertRaisesRegex(ValueError, "power_w"):
            calculate_electricity([{"name": "Прибор"}], 1, 1)
        with self.assertRaisesRegex(ValueError, "name"):
            calculate_electricity([{"name": "", "power_w": 1,
                "quantity": 1, "hours_per_day": 1, "load_factor": 1}], 1, 1)

    def test_rejects_non_finite_and_boolean_numbers(self):
        for invalid in (float("nan"), float("inf"), True):
            with self.subTest(value=invalid):
                with self.assertRaises(ValueError):
                    calculate_electricity([], invalid, 1)


if __name__ == "__main__":
    unittest.main()
