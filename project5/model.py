"""Загрузка модели CatBoost и построение матрицы признаков."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st
from catboost import CatBoostRegressor

from train_catboost import (
    CATEGORICAL_FEATURES,
    NUMERIC_FEATURES,
    add_derived,
    coerce_numeric,
)


class HeatModel:
    """Обёртка над обученной моделью: порядок и типы признаков берёт из модели."""

    def __init__(self, model_path: Path):
        self.path = model_path
        self.model = CatBoostRegressor()
        self.model.load_model(str(model_path))

        if not self.model.feature_names_:
            raise ValueError(
                "У модели нет имён признаков: обучайте её на DataFrame с колонками"
            )
        self.features = list(self.model.feature_names_)
        cat_indices = set(self.model.get_cat_feature_indices())
        self.categorical = [
            feature
            for index, feature in enumerate(self.features)
            if index in cat_indices
        ]

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        if frame is None or frame.empty:
            return np.array([], dtype=float)
        matrix = self._matrix(frame)
        values = np.asarray(self.model.predict(matrix), dtype=float)
        return np.clip(values, 0, None)

    def _matrix(self, frame: pd.DataFrame) -> pd.DataFrame:
        data = add_derived(frame.copy())

        for column in NUMERIC_FEATURES:
            if column not in data.columns:
                data[column] = np.nan
            else:
                data[column] = coerce_numeric(data[column])

        for column in CATEGORICAL_FEATURES:
            if column not in data.columns:
                data[column] = "NA"

        # Маски пропусков считаем до замены категорий на строку "NA",
        # иначе индикаторы пропусков всегда будут нулевыми.
        missing = {
            column: data[column].isna()
            for column in data.columns
        }

        if "weather_compensation" in data.columns:
            data["weather_compensation"] = data[
                "weather_compensation"
            ].map(_weather_compensation)

        for column in CATEGORICAL_FEATURES:
            data[column] = (
                data[column]
                .astype("object")
                .where(data[column].notna(), "NA")
                .astype(str)
            )

        matrix = pd.DataFrame(index=data.index)
        for feature in self.features:
            if feature.endswith("__isna"):
                base = feature[: -len("__isna")]
                if base in missing:
                    matrix[feature] = missing[base].astype(int)
                else:
                    matrix[feature] = 1
            elif feature in data.columns:
                matrix[feature] = data[feature]
            else:
                matrix[feature] = np.nan

        for column in self.categorical:
            if column in matrix.columns:
                matrix[column] = (
                    matrix[column]
                    .astype("object")
                    .where(matrix[column].notna(), "NA")
                    .astype(str)
                )
        return matrix


def _weather_compensation(value):
    if pd.isna(value):
        return "NA"
    if value in (1, 1.0, True):
        return "True"
    if value in (0, 0.0, False):
        return "False"
    return str(value)


@st.cache_resource(show_spinner=False, max_entries=2)
def load_model_cached(
    model_path: str, model_mtime: float
) -> tuple[HeatModel | None, str | None]:
    path = Path(model_path)
    if not path.exists():
        return None, "Файл модели не найден"
    try:
        return HeatModel(path), None
    except Exception as exc:  # noqa: BLE001 - сообщение показываем в интерфейсе
        return None, f"{type(exc).__name__}: {exc}"


def read_run_config(path: Path) -> dict:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def file_mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0
