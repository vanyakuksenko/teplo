"""Хранилище данных приложения: SQLite и простые запросы."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterable, Iterator

import numpy as np
import pandas as pd
import streamlit as st

from paths import DB_PATH

PREMISES_COLUMNS = [
    "object_id",
    "name",
    "address",
    "region",
    "premises_type",
    "heated_volume_m3",
    "build_year",
    "retrofit_year",
    "wall_material",
    "wall_thickness_m",
    "wall_insulation_mm",
    "window_area_m2",
    "window_type",
    "floor",
    "floors_total",
    "external_walls_n",
    "attic_insulation",
    "floor_base",
    "heating_type",
    "weather_compensation",
    "metering_type",
    "indoor_setpoint_c",
    "work_hours_week",
    "work_days_year",
    "visitors_day",
    "internal_gains_w_m2",
    "ventilation_type",
    "floor_area_m2",
]

READING_COLUMNS = [
    "reading_id",
    "object_id",
    "period",
    "actual_gcal",
    "outdoor_temp_c",
    "wind_speed_ms",
    "gsop",
    "note",
    "created_at",
]

WEATHER_COLUMNS = [
    "period",
    "outdoor_temp_c",
    "wind_speed_ms",
    "gsop",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS premises (
    object_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    address TEXT,
    region TEXT,
    premises_type TEXT,
    heated_volume_m3 REAL,
    build_year INTEGER,
    retrofit_year INTEGER,
    wall_material TEXT,
    wall_thickness_m REAL,
    wall_insulation_mm REAL,
    window_area_m2 REAL,
    window_type TEXT,
    floor INTEGER,
    floors_total INTEGER,
    external_walls_n INTEGER,
    attic_insulation TEXT,
    floor_base TEXT,
    heating_type TEXT,
    weather_compensation INTEGER,
    metering_type TEXT,
    indoor_setpoint_c REAL,
    work_hours_week REAL,
    work_days_year REAL,
    visitors_day REAL,
    internal_gains_w_m2 REAL,
    ventilation_type TEXT,
    floor_area_m2 REAL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS readings (
    reading_id INTEGER PRIMARY KEY AUTOINCREMENT,
    object_id TEXT NOT NULL REFERENCES premises(object_id) ON DELETE CASCADE,
    period TEXT NOT NULL,
    actual_gcal REAL NOT NULL,
    outdoor_temp_c REAL,
    wind_speed_ms REAL,
    gsop REAL,
    note TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(object_id, period)
);

CREATE TABLE IF NOT EXISTS weather (
    period TEXT PRIMARY KEY,
    outdoor_temp_c REAL,
    wind_speed_ms REAL,
    gsop REAL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS electricity_equipment (
    equipment_id INTEGER PRIMARY KEY,
    object_id TEXT NOT NULL REFERENCES premises(object_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    power_w REAL NOT NULL,
    quantity INTEGER NOT NULL,
    hours_per_day REAL NOT NULL,
    load_factor REAL NOT NULL,
    active INTEGER DEFAULT 1,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS electricity_readings (
    reading_id INTEGER PRIMARY KEY,
    object_id TEXT NOT NULL REFERENCES premises(object_id) ON DELETE CASCADE,
    period TEXT NOT NULL,
    days INTEGER NOT NULL,
    appliances_json TEXT NOT NULL,
    meter_start REAL,
    meter_end REAL,
    actual_kwh REAL,
    estimated_kwh REAL NOT NULL,
    tariff_per_kwh REAL NOT NULL,
    estimated_cost REAL NOT NULL,
    note TEXT,
    created_at TEXT,
    updated_at TEXT,
    UNIQUE(object_id, period),
    CHECK (meter_start IS NULL OR meter_start >= 0),
    CHECK (meter_end IS NULL OR meter_end >= 0),
    CHECK (meter_start IS NULL OR meter_end IS NULL OR meter_end >= meter_start)
);

CREATE TABLE IF NOT EXISTS water_readings (
    reading_id INTEGER PRIMARY KEY,
    object_id TEXT NOT NULL REFERENCES premises(object_id) ON DELETE CASCADE,
    period TEXT NOT NULL,
    visitors_per_day REAL NOT NULL,
    employees INTEGER NOT NULL,
    working_days INTEGER NOT NULL,
    liters_per_visitor REAL NOT NULL,
    liters_per_employee_day REAL NOT NULL,
    cleaning_count INTEGER NOT NULL,
    liters_per_cleaning REAL NOT NULL,
    tariff_per_m3 REAL NOT NULL,
    meter_start REAL,
    meter_end REAL,
    actual_m3 REAL,
    estimated_m3 REAL NOT NULL,
    estimated_cost REAL NOT NULL,
    visitor_consumption_m3 REAL NOT NULL,
    employee_consumption_m3 REAL NOT NULL,
    cleaning_consumption_m3 REAL NOT NULL,
    note TEXT,
    created_at TEXT,
    updated_at TEXT,
    UNIQUE(object_id, period),
    CHECK (meter_start IS NULL OR meter_start >= 0),
    CHECK (meter_end IS NULL OR meter_end >= 0),
    CHECK (meter_start IS NULL OR meter_end IS NULL OR meter_end >= meter_start)
);

CREATE INDEX IF NOT EXISTS idx_readings_period ON readings(period);
CREATE INDEX IF NOT EXISTS idx_readings_object ON readings(object_id);
CREATE INDEX IF NOT EXISTS idx_electricity_readings_period ON electricity_readings(period);
CREATE INDEX IF NOT EXISTS idx_electricity_readings_object ON electricity_readings(object_id);
CREATE INDEX IF NOT EXISTS idx_electricity_equipment_object ON electricity_equipment(object_id);
CREATE INDEX IF NOT EXISTS idx_water_readings_period ON water_readings(period);
CREATE INDEX IF NOT EXISTS idx_water_readings_object ON water_readings(object_id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, np.generic):
        return value.item()
    return value


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connection() as conn:
        conn.executescript(SCHEMA)


def _passport_select(alias: str = "p") -> str:
    return ", ".join(
        f"{alias}.{column}"
        for column in PREMISES_COLUMNS
        if column != "object_id"
    ) + f", {alias}.updated_at"


@st.cache_data(ttl=60, show_spinner=False)
def list_premises() -> pd.DataFrame:
    with connection() as conn:
        return pd.read_sql_query(
            "SELECT * FROM premises ORDER BY name", conn
        )


def get_premises(object_id: str) -> dict[str, Any] | None:
    with connection() as conn:
        row = conn.execute(
            "SELECT * FROM premises WHERE object_id = ?", (object_id,)
        ).fetchone()
    return dict(row) if row else None


def upsert_premises(data: dict[str, Any]) -> None:
    payload = {key: _clean(value) for key, value in data.items()}
    payload["updated_at"] = _now()
    columns = [column for column in PREMISES_COLUMNS if column in payload]
    columns.append("updated_at")
    placeholders = ", ".join("?" for _ in columns)
    updates = ", ".join(
        f"{column} = excluded.{column}"
        for column in columns
        if column != "object_id"
    )
    sql = (
        f"INSERT INTO premises ({', '.join(columns)}) VALUES ({placeholders}) "
        f"ON CONFLICT(object_id) DO UPDATE SET {updates}"
    )
    with connection() as conn:
        conn.execute(sql, [payload[column] for column in columns])
    _clear_read_caches()


def save_reading(data: dict[str, Any]) -> None:
    payload = {key: _clean(value) for key, value in data.items()}
    payload["created_at"] = _now()
    columns = [column for column in READING_COLUMNS if column in payload]
    if "created_at" not in columns:
        columns.append("created_at")
    placeholders = ", ".join("?" for _ in columns)
    updates = ", ".join(
        f"{column} = excluded.{column}"
        for column in columns
        if column not in ("reading_id", "object_id", "period")
    )
    sql = (
        f"INSERT INTO readings ({', '.join(columns)}) VALUES ({placeholders}) "
        f"ON CONFLICT(object_id, period) DO UPDATE SET {updates}"
    )
    with connection() as conn:
        conn.execute(sql, [payload[column] for column in columns])
    _clear_read_caches()


def get_reading(object_id: str, period: str) -> dict[str, Any] | None:
    with connection() as conn:
        row = conn.execute(
            "SELECT * FROM readings WHERE object_id = ? AND period = ?",
            (object_id, period),
        ).fetchone()
    return dict(row) if row else None


def _readings_query(where: str = "", params: tuple[Any, ...] = ()) -> pd.DataFrame:
    sql = (
        "SELECT r.reading_id, r.object_id, r.period, r.actual_gcal, "
        "r.outdoor_temp_c, r.wind_speed_ms, r.gsop, r.note, r.created_at, "
        f"{_passport_select('p')} "
        "FROM readings r JOIN premises p ON p.object_id = r.object_id "
        f"{where} ORDER BY r.period DESC, p.name"
    )
    with connection() as conn:
        return pd.read_sql_query(sql, conn, params=params)


@st.cache_data(ttl=60, show_spinner=False)
def get_all_readings() -> pd.DataFrame:
    return _readings_query()


@st.cache_data(ttl=60, show_spinner=False)
def get_readings_for_object(object_id: str) -> pd.DataFrame:
    return _readings_query("WHERE r.object_id = ?", (object_id,))


@st.cache_data(ttl=60, show_spinner=False)
def list_periods() -> list[str]:
    with connection() as conn:
        rows = conn.execute(
            "SELECT DISTINCT period FROM readings ORDER BY period DESC"
        ).fetchall()
    return [row["period"] for row in rows]


@st.cache_data(ttl=60, show_spinner=False)
def list_regions() -> list[str]:
    with connection() as conn:
        rows = conn.execute(
            "SELECT DISTINCT region FROM premises "
            "WHERE region IS NOT NULL AND TRIM(region) != '' ORDER BY region"
        ).fetchall()
    return [row["region"] for row in rows]


@st.cache_data(ttl=60, show_spinner=False)
def get_weather(period: str) -> dict[str, Any] | None:
    with connection() as conn:
        row = conn.execute(
            "SELECT * FROM weather WHERE period = ?", (period,)
        ).fetchone()
    return dict(row) if row else None


@st.cache_data(ttl=60, show_spinner=False)
def list_weather() -> pd.DataFrame:
    with connection() as conn:
        frame = pd.read_sql_query(
            "SELECT period, outdoor_temp_c, wind_speed_ms, gsop "
            "FROM weather ORDER BY period DESC",
            conn,
        )
    if frame.empty:
        frame = pd.DataFrame(
            {
                "period": pd.Series(dtype="string"),
                "outdoor_temp_c": pd.Series(dtype="float"),
                "wind_speed_ms": pd.Series(dtype="float"),
                "gsop": pd.Series(dtype="float"),
            }
        )
    return frame


def upsert_weather_many(rows: Iterable[dict[str, Any]]) -> int:
    now = _now()
    payload = []
    for row in rows:
        period = str(row.get("period", "")).strip()
        if not period:
            continue
        payload.append(
            (
                period,
                _clean(row.get("outdoor_temp_c")),
                _clean(row.get("wind_speed_ms")),
                _clean(row.get("gsop")),
                now,
            )
        )
    if not payload:
        return 0
    with connection() as conn:
        conn.executemany(
            "INSERT INTO weather "
            "(period, outdoor_temp_c, wind_speed_ms, gsop, updated_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(period) DO UPDATE SET "
            "outdoor_temp_c = excluded.outdoor_temp_c, "
            "wind_speed_ms = excluded.wind_speed_ms, "
            "gsop = excluded.gsop, "
            "updated_at = excluded.updated_at",
            payload,
        )
    _clear_read_caches()
    return len(payload)


def _resource_object_id(value: Any) -> str:
    object_id = str(value).strip() if value is not None else ""
    if not object_id:
        raise ValueError("Поле 'object_id' обязательно.")
    with connection() as conn:
        exists = conn.execute(
            "SELECT 1 FROM premises WHERE object_id = ?", (object_id,)
        ).fetchone()
    if exists is None:
        raise ValueError(f"Отделение с object_id '{object_id}' не найдено.")
    return object_id


def _resource_period(value: Any) -> str:
    period = str(value).strip() if value is not None else ""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
        raise ValueError("Поле 'period' должно иметь формат YYYY-MM.")
    return period


def _resource_number(value: Any, field: str, *, integer: bool = False) -> float | int:
    value = _clean(value)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Поле '{field}' должно быть числом.")
    number = float(value)
    if not np.isfinite(number) or number < 0:
        raise ValueError(f"Поле '{field}' должно быть конечным и неотрицательным.")
    if integer:
        if not number.is_integer():
            raise ValueError(f"Поле '{field}' должно быть целым числом.")
        return int(number)
    return number


def _meter_values(data: dict[str, Any]) -> tuple[float | None, float | None, float | None]:
    start = _clean(data.get("meter_start"))
    end = _clean(data.get("meter_end"))
    if start is None and end is None:
        return None, None, None
    if start is None or end is None:
        raise ValueError("Поля 'meter_start' и 'meter_end' нужно указать вместе.")
    start = _resource_number(start, "meter_start")
    end = _resource_number(end, "meter_end")
    if end < start:
        raise ValueError("Поле 'meter_end' не может быть меньше 'meter_start'.")
    return start, end, end - start


def _resource_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row else None


def get_electricity_equipment(object_id: str) -> list[dict[str, Any]]:
    """Вернуть сохранённые приборы отделения по equipment_id."""
    object_id = _resource_object_id(object_id)
    with connection() as conn:
        rows = conn.execute(
            "SELECT * FROM electricity_equipment WHERE object_id = ? "
            "ORDER BY equipment_id", (object_id,)
        ).fetchall()
    return [dict(row) for row in rows]


def save_electricity_equipment(object_id: str, appliances: Iterable[dict[str, Any]]) -> None:
    """Заменить список приборов отделения одной атомарной транзакцией.

    Каждый прибор должен содержать name, power_w, quantity, hours_per_day и
    load_factor; active опционален. Существующие equipment_id при такой
    замене не сохраняются.
    """
    object_id = _resource_object_id(object_id)
    now = _now()
    rows = []
    for index, appliance in enumerate(appliances):
        if not isinstance(appliance, dict):
            raise ValueError(f"Прибор {index} должен быть словарём.")
        name = str(appliance.get("name", "")).strip()
        if not name:
            raise ValueError(f"Поле 'appliances[{index}].name' обязательно.")
        power = _resource_number(appliance.get("power_w"), f"appliances[{index}].power_w")
        quantity = _resource_number(appliance.get("quantity"), f"appliances[{index}].quantity", integer=True)
        hours = _resource_number(appliance.get("hours_per_day"), f"appliances[{index}].hours_per_day")
        load = _resource_number(appliance.get("load_factor"), f"appliances[{index}].load_factor")
        if load > 1:
            raise ValueError(f"Поле 'appliances[{index}].load_factor' должно быть не больше 1.")
        active = appliance.get("active", 1)
        if active not in (0, 1, False, True):
            raise ValueError(f"Поле 'appliances[{index}].active' должно быть 0 или 1.")
        rows.append((object_id, name, power, quantity, hours, load, int(active), now))

    with connection() as conn:
        conn.execute("DELETE FROM electricity_equipment WHERE object_id = ?", (object_id,))
        conn.executemany(
            "INSERT INTO electricity_equipment "
            "(object_id, name, power_w, quantity, hours_per_day, load_factor, active, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows,
        )


def save_electricity_reading(data: dict[str, Any]) -> None:
    """Сохранить месячную оценку электричества и необязательные показания.

    Фактическое потребление рассчитывается только из двух показаний; при
    отсутствии обоих остаётся NULL. appliances может быть списком словарей,
    либо вызывающий код может передать JSON-строку в appliances_json.
    """
    if not isinstance(data, dict):
        raise ValueError("Показание должно быть словарём.")
    object_id = _resource_object_id(data.get("object_id"))
    period = _resource_period(data.get("period"))
    days = _resource_number(data.get("days"), "days", integer=True)
    if "appliances_json" in data:
        try:
            appliances_json = data["appliances_json"]
            appliances = json.loads(appliances_json) if isinstance(appliances_json, str) else appliances_json
            if not isinstance(appliances, list):
                raise ValueError
            appliances_json = json.dumps(appliances, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, json.JSONDecodeError, ValueError):
            raise ValueError("Поле 'appliances_json' должно быть JSON-массивом приборов.") from None
    else:
        appliances = data.get("appliances")
        if not isinstance(appliances, list):
            raise ValueError("Поле 'appliances' должно быть списком приборов.")
        appliances_json = json.dumps(appliances, ensure_ascii=False, separators=(",", ":"))
    start, end, actual = _meter_values(data)
    estimated = _resource_number(data.get("estimated_kwh"), "estimated_kwh")
    tariff = _resource_number(data.get("tariff_per_kwh"), "tariff_per_kwh")
    cost = _resource_number(data.get("estimated_cost"), "estimated_cost")
    now = _now()
    with connection() as conn:
        conn.execute(
            "INSERT INTO electricity_readings "
            "(object_id, period, days, appliances_json, meter_start, meter_end, actual_kwh, "
            "estimated_kwh, tariff_per_kwh, estimated_cost, note, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(object_id, period) DO UPDATE SET days=excluded.days, "
            "appliances_json=excluded.appliances_json, meter_start=excluded.meter_start, "
            "meter_end=excluded.meter_end, actual_kwh=excluded.actual_kwh, "
            "estimated_kwh=excluded.estimated_kwh, tariff_per_kwh=excluded.tariff_per_kwh, "
            "estimated_cost=excluded.estimated_cost, note=excluded.note, updated_at=excluded.updated_at",
            (object_id, period, days, appliances_json, start, end, actual, estimated,
             tariff, cost, _clean(data.get("note")), now, now),
        )
    _clear_read_caches()


def get_electricity_reading(object_id: str, period: str) -> dict[str, Any] | None:
    """Получить месячную запись электричества; appliances_json — снимок ввода."""
    object_id = _resource_object_id(object_id)
    period = _resource_period(period)
    with connection() as conn:
        row = conn.execute(
            "SELECT * FROM electricity_readings WHERE object_id = ? AND period = ?",
            (object_id, period),
        ).fetchone()
    return _resource_row(row)


@st.cache_data(ttl=60, show_spinner=False)
def get_all_electricity_readings() -> pd.DataFrame:
    """Получить записи электричества с паспортными данными отделения."""
    with connection() as conn:
        return pd.read_sql_query(
            "SELECT e.*, p.name, p.address, p.region, p.premises_type, p.floor_area_m2 "
            "FROM electricity_readings e JOIN premises p ON p.object_id=e.object_id "
            "ORDER BY e.period DESC, p.name", conn
        )


def save_water_reading(data: dict[str, Any]) -> None:
    """Сохранить месячную оценку воды и фактическое потребление по счётчику."""
    if not isinstance(data, dict):
        raise ValueError("Показание должно быть словарём.")
    object_id = _resource_object_id(data.get("object_id"))
    period = _resource_period(data.get("period"))
    fields = (
        ("visitors_per_day", False), ("employees", True), ("working_days", True),
        ("liters_per_visitor", False), ("liters_per_employee_day", False),
        ("cleaning_count", True), ("liters_per_cleaning", False),
        ("tariff_per_m3", False), ("estimated_m3", False), ("estimated_cost", False),
        ("visitor_consumption_m3", False), ("employee_consumption_m3", False),
        ("cleaning_consumption_m3", False),
    )
    values = {name: _resource_number(data.get(name), name, integer=integer)
              for name, integer in fields}
    start, end, actual = _meter_values(data)
    now = _now()
    columns = ["object_id", "period"] + [name for name, _ in fields] + [
        "meter_start", "meter_end", "actual_m3", "note", "created_at", "updated_at"
    ]
    args = [object_id, period] + [values[name] for name, _ in fields] + [
        start, end, actual, _clean(data.get("note")), now, now
    ]
    updates = ", ".join(
        f"{column}=excluded.{column}" for column in columns
        if column not in ("object_id", "period", "created_at")
    )
    sql = (
        f"INSERT INTO water_readings ({', '.join(columns)}) "
        f"VALUES ({', '.join('?' for _ in columns)}) "
        f"ON CONFLICT(object_id, period) DO UPDATE SET {updates}"
    )
    with connection() as conn:
        conn.execute(sql, args)
    _clear_read_caches()


def get_water_reading(object_id: str, period: str) -> dict[str, Any] | None:
    """Получить месячную запись водопотребления."""
    object_id = _resource_object_id(object_id)
    period = _resource_period(period)
    with connection() as conn:
        row = conn.execute(
            "SELECT * FROM water_readings WHERE object_id = ? AND period = ?",
            (object_id, period),
        ).fetchone()
    return _resource_row(row)


@st.cache_data(ttl=60, show_spinner=False)
def get_all_water_readings() -> pd.DataFrame:
    """Получить записи воды с паспортными данными отделения."""
    with connection() as conn:
        return pd.read_sql_query(
            "SELECT w.*, p.name, p.address, p.region, p.premises_type, p.floor_area_m2 "
            "FROM water_readings w JOIN premises p ON p.object_id=w.object_id "
            "ORDER BY w.period DESC, p.name", conn
        )


def _clear_read_caches() -> None:
    for func in (
        list_premises,
        get_all_readings,
        get_readings_for_object,
        list_periods,
        list_regions,
        get_weather,
        list_weather,
        get_all_electricity_readings,
        get_all_water_readings,
    ):
        func.clear()
