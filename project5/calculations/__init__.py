"""Независимые расчёты потребления ресурсов для EnergoControl.

Примеры:
    from calculations import calculate_electricity, calculate_water
"""

from .electricity import calculate_electricity
from .water import calculate_water

__all__ = ["calculate_electricity", "calculate_water"]
