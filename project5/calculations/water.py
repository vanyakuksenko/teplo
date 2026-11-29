"""Оценка месячного/периодного потребления воды по заданным вводным.

Все объёмы на человека и уборку задаются в литрах, количество рабочих
дней и уборок — в штуках, тариф — в валюте за м³. Результат выражается
в м³ и является оценкой, а не показанием водосчётчика. Нормативы не
заданы модулем: все удельные расходы передаются вызывающей стороной.

Пример:
    result = calculate_water(
        visitors_per_day=80,
        employees=5,
        working_days=22,
        liters_per_visitor=2,
        liters_per_employee_day=25,
        cleaning_count=8,
        liters_per_cleaning=150,
        tariff_per_m3=50,
    )
    # {'total_m3': 7.47, 'estimated_cost': 373.5,
    #  'visitor_consumption_m3': 3.52, 'employee_consumption_m3': 2.75,
    #  'cleaning_consumption_m3': 1.2}
"""

from math import isfinite
from typing import Any


def _number(value: Any, field: str, *, minimum: float = 0.0) -> float:
    """Проверить числовое значение: конечное и не меньше minimum."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Поле '{field}' должно быть числом.")
    numeric = float(value)
    if not isfinite(numeric):
        raise ValueError(f"Поле '{field}' должно быть конечным числом.")
    if numeric < minimum:
        raise ValueError(f"Поле '{field}' не может быть меньше {minimum:g}.")
    return numeric


def calculate_water(
    visitors_per_day: float,
    employees: float,
    working_days: float,
    liters_per_visitor: float,
    liters_per_employee_day: float,
    cleaning_count: float,
    liters_per_cleaning: float,
    tariff_per_m3: float,
) -> dict[str, float]:
    """Рассчитать оценочное потребление воды и стоимость за период.

    Args:
        visitors_per_day: Число посетителей в день (неотрицательное).
        employees: Число сотрудников (неотрицательное).
        working_days: Число рабочих дней периода.
        liters_per_visitor: Удельный расход в литрах на посетителя.
        liters_per_employee_day: Удельный расход в литрах на сотрудника
            за рабочий день.
        cleaning_count: Число уборок за период.
        liters_per_cleaning: Расход воды в литрах на одну уборку.
        tariff_per_m3: Стоимость одного кубического метра, неотрицательная.

    Returns:
        Словарь с оценочным общим потреблением ``total_m3``, стоимостью
        ``estimated_cost`` и объёмами по посетителям, сотрудникам и уборке.
        Все числовые результаты округлены только после вычислений до двух
        знаков; объёмы выражены в м³.

    Raises:
        ValueError: Если значение не числовое, отрицательное или не конечное.
    """
    fields = {
        "visitors_per_day": visitors_per_day,
        "employees": employees,
        "working_days": working_days,
        "liters_per_visitor": liters_per_visitor,
        "liters_per_employee_day": liters_per_employee_day,
        "cleaning_count": cleaning_count,
        "liters_per_cleaning": liters_per_cleaning,
        "tariff_per_m3": tariff_per_m3,
    }
    values = {name: _number(value, name) for name, value in fields.items()}

    visitor_liters = values["visitors_per_day"] * values["liters_per_visitor"] * values["working_days"]
    employee_liters = values["employees"] * values["liters_per_employee_day"] * values["working_days"]
    cleaning_liters = values["cleaning_count"] * values["liters_per_cleaning"]
    visitor_m3 = visitor_liters / 1000
    employee_m3 = employee_liters / 1000
    cleaning_m3 = cleaning_liters / 1000
    total_m3 = (visitor_liters + employee_liters + cleaning_liters) / 1000

    return {
        "total_m3": round(total_m3, 2),
        "estimated_cost": round(total_m3 * values["tariff_per_m3"], 2),
        "visitor_consumption_m3": round(visitor_m3, 2),
        "employee_consumption_m3": round(employee_m3, 2),
        "cleaning_consumption_m3": round(cleaning_m3, 2),
    }
