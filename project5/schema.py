"""Схема полей, справочники и значения по умолчанию."""

from __future__ import annotations

PREMISES_TYPE_OPTIONS = [
    ("Встроенное в МКД", "embedded"),
    ("Отдельно стоящее", "standalone"),
    ("Модульное", "modular"),
    ("Прочее", "other"),
]

WALL_MATERIAL_OPTIONS = [
    ("Кирпич", "brick"),
    ("Панель", "panel"),
    ("Дерево", "wood"),
    ("Блок", "block"),
    ("Монолит", "monolith"),
    ("Прочее", "other"),
]

WINDOW_TYPE_OPTIONS = [
    ("Деревянные", "wood"),
    ("ПВХ, однокамерный", "pvc_1"),
    ("ПВХ, двухкамерный", "pvc_2"),
    ("Прочее", "other"),
]

ATTIC_INSULATION_OPTIONS = [
    ("Утеплён", "yes"),
    ("Не утеплён", "no"),
    ("Частично", "partial"),
    ("Нет данных", "unknown"),
]

FLOOR_BASE_OPTIONS = [
    ("По грунту", "ground"),
    ("Над подвалом", "basement"),
    ("Плита", "slab"),
    ("Нет данных", "unknown"),
]

HEATING_TYPE_OPTIONS = [
    ("Центральное", "central"),
    ("ИТП", "itp"),
    ("Автономное", "autonomous"),
    ("Электрическое", "electric"),
    ("Печное", "stove"),
    ("Прочее", "other"),
]

METERING_TYPE_OPTIONS = [
    ("Счётчик", "meter"),
    ("Пропорционально площади", "area"),
    ("Договорная нагрузка", "contract"),
]

VENTILATION_TYPE_OPTIONS = [
    ("Естественная вытяжка", "natural"),
    ("Принудительная вытяжная", "exhaust"),
    ("Приточно-вытяжная", "supply_exhaust"),
    ("С рекуперацией", "recuperation"),
    ("Без вентиляции", "none"),
    ("Нет данных", "unknown"),
]

WEATHER_COMPENSATION_OPTIONS = [
    ("Есть", 1),
    ("Нет", 0),
]

CATEGORY_OPTIONS = {
    "premises_type": PREMISES_TYPE_OPTIONS,
    "wall_material": WALL_MATERIAL_OPTIONS,
    "window_type": WINDOW_TYPE_OPTIONS,
    "attic_insulation": ATTIC_INSULATION_OPTIONS,
    "floor_base": FLOOR_BASE_OPTIONS,
    "heating_type": HEATING_TYPE_OPTIONS,
    "metering_type": METERING_TYPE_OPTIONS,
    "ventilation_type": VENTILATION_TYPE_OPTIONS,
    "weather_compensation": WEATHER_COMPENSATION_OPTIONS,
}

CATEGORY_LABELS = {
    column: {value: label for label, value in options}
    for column, options in CATEGORY_OPTIONS.items()
}

DEFAULTS = {
    "premises_type": "embedded",
    "heated_volume_m3": 150.0,
    "build_year": 1980,
    "retrofit_year": 0,
    "wall_material": "brick",
    "wall_thickness_m": 0.50,
    "wall_insulation_mm": 0.0,
    "window_area_m2": 15.0,
    "window_type": "wood",
    "floor": 1,
    "floors_total": 2,
    "external_walls_n": 2,
    "attic_insulation": "unknown",
    "floor_base": "unknown",
    "heating_type": "central",
    "weather_compensation": 0,
    "metering_type": "meter",
    "indoor_setpoint_c": 20.0,
    "work_hours_week": 40.0,
    "work_days_year": 300.0,
    "visitors_day": 80.0,
    "internal_gains_w_m2": 15.0,
    "ventilation_type": "natural",
    "floor_area_m2": 0.0,
}

WEATHER_DEFAULTS = {
    "outdoor_temp_c": -5.0,
    "wind_speed_ms": 3.0,
    "gsop": 4500.0,
}

PASSPORT_LABELS = {
    "object_id": "ID отделения",
    "name": "Название",
    "address": "Адрес",
    "region": "Регион",
    "premises_type": "Тип помещения",
    "heated_volume_m3": "Отапливаемый объём, м³",
    "build_year": "Год постройки",
    "retrofit_year": "Год капремонта",
    "wall_material": "Материал стен",
    "wall_thickness_m": "Толщина стен, м",
    "wall_insulation_mm": "Утеплитель, мм",
    "window_area_m2": "Площадь окон, м²",
    "window_type": "Тип окон",
    "floor": "Этаж",
    "floors_total": "Этажей в здании",
    "external_walls_n": "Наружных стен",
    "attic_insulation": "Утепление чердака",
    "floor_base": "Пол",
    "heating_type": "Отопление",
    "weather_compensation": "Погодное регулирование",
    "metering_type": "Способ учёта",
    "indoor_setpoint_c": "Уставка, °C",
    "work_hours_week": "Часов в неделю",
    "work_days_year": "Дней в году",
    "visitors_day": "Посетителей в сутки",
    "internal_gains_w_m2": "Теплопоступления, Вт/м²",
    "ventilation_type": "Вентиляция",
    "floor_area_m2": "Площадь помещения, м²",
}
