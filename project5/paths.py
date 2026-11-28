"""Пути к данным и артефактам приложения."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent

DB_PATH = Path(
    os.environ.get("HEAT_DB_PATH", ROOT / "data" / "app.db")
).expanduser()

MODEL_PATH = Path(
    os.environ.get("HEAT_MODEL_PATH", ROOT / "models" / "catboost_heat.cbm")
).expanduser()

CONFIG_PATH = Path(
    os.environ.get("HEAT_CONFIG_PATH", MODEL_PATH.parent / "run_config.json")
).expanduser()
