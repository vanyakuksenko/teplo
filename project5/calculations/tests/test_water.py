"""Тесты расчёта воды на стандартном unittest."""

import unittest

from calculations.water import calculate_water


class WaterTests(unittest.TestCase):
    def test_calculates_components_total_and_cost(self):
        result = calculate_water(
            visitors_per_day=80, employees=5, working_days=22,
            liters_per_visitor=2, liters_per_employee_day=25,
            cleaning_count=8, liters_per_cleaning=150, tariff_per_m3=50,
        )
        self.assertEqual(result, {
            "total_m3": 7.47,
            "estimated_cost": 373.5,
            "visitor_consumption_m3": 3.52,
            "employee_consumption_m3": 2.75,
            "cleaning_consumption_m3": 1.2,
        })

    def test_all_zero_values(self):
        result = calculate_water(0, 0, 0, 0, 0, 0, 0, 0)
        self.assertEqual(result, {
            "total_m3": 0.0,
            "estimated_cost": 0.0,
            "visitor_consumption_m3": 0.0,
            "employee_consumption_m3": 0.0,
            "cleaning_consumption_m3": 0.0,
        })

    def test_zero_tariff_keeps_consumption(self):
        result = calculate_water(10, 0, 1, 100, 0, 0, 0, 0)
        self.assertEqual(result["visitor_consumption_m3"], 1.0)
        self.assertEqual(result["total_m3"], 1.0)
        self.assertEqual(result["estimated_cost"], 0.0)

    def test_rejects_each_negative_input_with_field_name(self):
        names = (
            "visitors_per_day", "employees", "working_days",
            "liters_per_visitor", "liters_per_employee_day",
            "cleaning_count", "liters_per_cleaning", "tariff_per_m3",
        )
        values = [0] * len(names)
        for index, name in enumerate(names):
            with self.subTest(field=name):
                invalid = values.copy()
                invalid[index] = -1
                with self.assertRaisesRegex(ValueError, name):
                    calculate_water(*invalid)

    def test_rejects_non_finite_and_boolean(self):
        for invalid in (float("nan"), float("inf"), True):
            with self.subTest(value=invalid):
                with self.assertRaises(ValueError):
                    calculate_water(invalid, 0, 0, 0, 0, 0, 0, 0)

    def test_rounds_reported_outputs_to_two_decimals(self):
        result = calculate_water(1, 0, 1, 5, 0, 0, 0, 1)
        self.assertEqual(result["total_m3"], 0.01)
        self.assertEqual(result["estimated_cost"], 0.01)


if __name__ == "__main__":
    unittest.main()
