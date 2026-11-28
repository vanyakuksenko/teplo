"""Оценка потребления электроэнергии по списку приборов.

Расчётные значения являются оценкой, а не показаниями электросчётчика.
Все поля мощности заданы в ваттах, времени — в часах, тарифа — в валюте
за кВт·ч; потребление возвращается в кВт·ч.

Пример:
    result = calculate_electricity(
        [
            {"name": "Освещение", "power_w": 20, "quantity": 10,
             "hours_per_day": 8, "load_factor": 1},
            {"name": "Компьютер", "power_w": 200, "quantity": 2,
             "hours_per_day": 6, "load_factor": 0.5},
        ],
        days=22,
        tariff_per_kwh=6.5,
    )
    # {'total_kwh': 61.6, 'estimated_cost': 400.4, 'breakdown': [...]}
"""

from collections.abc import Mapping, Sequence
from math import isfinite
from typing import Any


def _number(value: Any, field: str, *, minimum: float = 0.0) -> float:
    """Проверить, что значение числовое, конечно и не меньше minimum."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Поле '{field}' должно быть числом.")
    numeric = float(value)
    if not isfinite(numeric):
        raise ValueError(f"Поле '{field}' должно быть конечным числом.")
    if numeric < minimum:
        raise ValueError(f"Поле '{field}' не может быть меньше {minimum:g}.")
    return numeric


def calculate_electricity(
    appliances: Sequence[Mapping[str, Any]],
    days: float,
    tariff_per_kwh: float,
) -> dict[str, Any]:
    """Рассчитать оценочное потребление и стоимость электроэнергии.

    Args:
        appliances: Последовательность приборов. Каждый прибор содержит
            ``name`` (непустая строка), ``power_w`` (Вт), ``quantity``
            (количество, неотрицательное), ``hours_per_day`` (ч/день) и
            ``load_factor`` (коэффициент от 0 до 1).
        days: Длительность периода в днях, неотрицательное число.
        tariff_per_kwh: Стоимость одного кВт·ч, неотрицательное число.

    Returns:
        Словарь с ``total_kwh`` и ``estimated_cost``, округлёнными до
        двух знаков, и ``breakdown`` — список результатов по приборам
        (название и оценочное потребление в кВт·ч).

    Raises:
        ValueError: Если приборы или любое поле имеют неверный тип,
            отрицательное/не конечное значение, либо нагрузка вне [0, 1].
    """
    if isinstance(appliances, (str, bytes)) or not isinstance(appliances, Sequence):
        raise ValueError("Поле 'appliances' должно быть последовательностью приборов.")
    period_days = _number(days, "days")
    tariff = _number(tariff_per_kwh, "tariff_per_kwh")

    raw_breakdown: list[tuple[str, float]] = []
    total_unrounded = 0.0
    required = ("name", "power_w", "quantity", "hours_per_day", "load_factor")
    for index, appliance in enumerate(appliances):
        prefix = f"appliances[{index}]"
        if not isinstance(appliance, Mapping):
            raise ValueError(f"Поле '{prefix}' должно содержать объект прибора.")
        missing = [field for field in required if field not in appliance]
        if missing:
            raise ValueError(f"В '{prefix}' отсутствует поле '{missing[0]}'.")
        name = appliance["name"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Поле '{prefix}.name' должно быть непустой строкой.")
        power = _number(appliance["power_w"], f"{prefix}.power_w")
        quantity = _number(appliance["quantity"], f"{prefix}.quantity")
        hours = _number(appliance["hours_per_day"], f"{prefix}.hours_per_day")
        load = _number(appliance["load_factor"], f"{prefix}.load_factor")
        if load > 1:
            raise ValueError(f"Поле '{prefix}.load_factor' должно быть от 0 до 1.")
        consumption = power * quantity * hours * period_days * load / 1000
        raw_breakdown.append((name.strip(), consumption))
        total_unrounded += consumption

    return {
        "total_kwh": round(total_unrounded, 2),
        "estimated_cost": round(total_unrounded * tariff, 2),
        "breakdown": [
            {"name": name, "consumption_kwh": round(consumption, 2)}
            for name, consumption in raw_breakdown
        ],
    }
