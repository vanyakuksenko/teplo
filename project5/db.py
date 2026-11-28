"""Хранилище данных приложения: SQLite и простые запросы."""

from __future__ import annotations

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

CREATE INDEX IF NOT EXISTS idx_readings_period ON readings(period);
CREATE INDEX IF NOT EXISTS idx_readings_object ON readings(object_id);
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


def _clear_read_caches() -> None:
    for func in (
        list_premises,
        get_all_readings,
        get_readings_for_object,
        list_periods,
        list_regions,
        get_weather,
        list_weather,
    ):
        func.clear()
