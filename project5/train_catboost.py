"""
Обучение CatBoost для прогноза расхода тепла помещениями ОПС Почты России.

Зависимости:
    pip install catboost pandas numpy scikit-learn pyarrow openpyxl

Примеры:
    python train_catboost.py --data data.csv
    python train_catboost.py --data data.xlsx --target heat_gcal --folds 5
    python train_catboost.py --demo          # проверка на синтетике
    python train_catboost.py --data data.csv --shap --missing-indicators

Ожидаемые колонки — см. "признаки для модели.txt".
Скрипт терпим к отсутствию части колонок: берёт только те, что есть,
и предупреждает о пропавших.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from catboost import CatBoostRegressor, Pool
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import KFold

# ---------------------------------------------------------------------------
# Схема признаков
# ---------------------------------------------------------------------------

NUMERIC_FEATURES = [
    "heated_volume_m3",
    "outdoor_temp_c",
    "wind_speed_ms",
    "gsop",
    "build_year",
    "retrofit_year",
    "wall_thickness_m",
    "wall_insulation_mm",
    "window_area_m2",
    "floor",
    "floors_total",
    "external_walls_n",
    "indoor_setpoint_c",
    "work_hours_week",
    "work_days_year",
    "visitors_day",
    "internal_gains_w_m2",
]

CATEGORICAL_FEATURES = [
    "premises_type",
    "wall_material",
    "window_type",
    "attic_insulation",
    "floor_base",
    "heating_type",
    "weather_compensation",
    "metering_type",
    "ventilation_type",
]

# Физически очевидные направления: +1 — больше признак, больше расход;
# -1 — больше признак, меньше расход.
MONOTONE = {
    "heated_volume_m3": 1,
    "gsop": 1,
    "window_area_m2": 1,
    "indoor_setpoint_c": 1,
    "outdoor_temp_c": -1,
}

LOSSES = {
    "tweedie": "Tweedie:variance_power=1.5",
    "rmse": "RMSE",
    "mae": "MAE",
}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Демо-данные (для проверки пайплайна без реального датасета)
# ---------------------------------------------------------------------------

def make_demo(seed: int = 42, n_objects: int = 400, months: int = 12) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = n_objects
    n_buildings = max(1, n // 3)

    volume = np.clip(rng.lognormal(4.85, 0.45, n), 30, 900)
    gsop = np.clip(rng.normal(4500, 1000, n), 1800, 8000)
    build_year = rng.integers(1930, 2022, n)
    retrofit_year = np.where(
        rng.random(n) < 0.25, rng.integers(2000, 2025, n), 0
    )
    wall_material = rng.choice(
        ["brick", "panel", "wood", "block", "monolith"], n, p=[.25, .2, .2, .2, .15]
    )
    wall_thickness = np.round(rng.uniform(0.25, 0.75, n), 2)
    wall_insulation = np.where(
        rng.random(n) < 0.35, rng.integers(30, 150, n), 0
    ).astype(float)
    wall_insulation[rng.random(n) < 0.06] = np.nan

    window_area = np.clip(volume ** (2 / 3) * rng.uniform(0.08, 0.25, n), 3, 120)
    window_type = rng.choice(["wood", "pvc_1", "pvc_2"], n, p=[.4, .35, .25])
    floor = rng.integers(1, 6, n)
    floors_total = floor + rng.integers(0, 5, n)
    external_walls_n = rng.integers(1, 5, n)
    attic_insulation = rng.choice(["yes", "no", "partial"], n, p=[.45, .35, .2])
    floor_base = rng.choice(["ground", "basement", "slab"], n, p=[.3, .4, .3])
    heating_type = rng.choice(
        ["central", "itp", "autonomous", "electric"], n, p=[.55, .2, .15, .1]
    )
    weather_compensation = rng.choice([True, False], n, p=[.4, .6])
    metering_type = rng.choice(["meter", "area", "contract"], n, p=[.45, .35, .2])
    indoor_setpoint = rng.choice([18.0, 20.0, 22.0, 23.0], n, p=[.15, .5, .25, .1])
    indoor_setpoint[rng.random(n) < 0.05] = np.nan
    work_hours_week = rng.choice([40.0, 45.0, 50.0, 60.0], n)
    work_days_year = rng.choice([250.0, 300.0, 350.0, 365.0], n)
    visitors_day = rng.poisson(80, n).astype(float)
    visitors_day[rng.random(n) < 0.04] = np.nan
    internal_gains = np.round(rng.uniform(8, 25, n), 1)
    ventilation_type = rng.choice(
        ["natural", "exhaust", "supply_exhaust", "recuperation"], n, p=[.55, .15, .2, .1]
    )
    ventilation_type[rng.random(n) < 0.08] = np.nan
    premises_type = rng.choice(
        ["embedded", "standalone", "modular"], n, p=[.5, .35, .15]
    )
    heat_source = rng.choice(["meter", "invoice", "norm"], n, p=[.45, .35, .2])

    period = pd.PeriodIndex(
        [f"2024-{m:02d}" for m in range(1, months + 1)], freq="M"
    )
    period_str = period.astype(str)

    def repeat(x: np.ndarray) -> np.ndarray:
        return np.repeat(x, months)

    annual_mean = 20.0 - gsop / 210.0
    t_month = np.tile(
        annual_mean[:, None]
        + 13.0 * np.cos(2 * np.pi * (np.arange(months) / 12.0)),
        (1, 1),
    ).ravel()

    wind_base = rng.gamma(2.0, 1.3, n)
    wind_month = np.tile(
        wind_base[:, None]
        * (1.0 + 0.25 * np.cos(2 * np.pi * (np.arange(months) / 12.0))),
        (1, 1),
    ) + rng.normal(0.0, 0.4, (n, months))
    wind_month = np.clip(wind_month, 0.3, 12.0).ravel()

    setpoint = repeat(indoor_setpoint)
    setpoint = np.where(np.isnan(setpoint), 20.0, setpoint)
    d_t = np.clip(setpoint - t_month, 5, None)

    q = (0.00016 * repeat(volume) + 0.0012 * repeat(window_area)) * d_t
    q *= 1.0 - 0.002 * np.nan_to_num(repeat(wall_insulation), nan=0.0)
    q *= np.where(repeat(attic_insulation) == "no", 1.15, 1.0)
    q *= np.where(
        (repeat(floor_base) == "ground") & (repeat(floor) == 1), 1.10, 1.0
    )
    q *= np.select(
        [repeat(heating_type) == "itp", repeat(heating_type) == "autonomous"],
        [0.95, 1.05],
        default=1.0,
    )
    q *= np.where(repeat(weather_compensation), 0.90, 1.0)
    q *= np.select(
        [repeat(ventilation_type) == "recuperation", repeat(ventilation_type) == "exhaust"],
        [0.85, 1.05],
        default=1.0,
    )
    leakage = np.select(
        [repeat(wall_material) == "wood", repeat(window_type) == "wood"],
        [0.030, 0.020],
        default=0.010,
    )
    q *= 1.0 + leakage * wind_month
    q *= rng.lognormal(0.0, 0.12, q.size)
    q -= 0.00004 * np.nan_to_num(repeat(visitors_day), nan=0.0) * repeat(work_days_year) / 12
    q = np.clip(q, 0, None)
    q[rng.random(q.size) < 0.05] = 0.0

    return pd.DataFrame(
        {
            "object_id": repeat(np.arange(n)).astype(str),
            "building_id": repeat(rng.integers(0, n_buildings, n)).astype(str),
            "period": np.tile(period_str, n),
            "heat_gcal": np.round(q, 3),
            "heat_source": repeat(heat_source),
            "premises_type": repeat(premises_type),
            "heated_volume_m3": np.round(repeat(volume), 1),
            "outdoor_temp_c": np.round(t_month, 1),
            "wind_speed_ms": np.round(wind_month, 1),
            "gsop": np.round(repeat(gsop), 0),
            "build_year": repeat(build_year),
            "retrofit_year": repeat(retrofit_year),
            "wall_material": repeat(wall_material),
            "wall_thickness_m": repeat(wall_thickness),
            "wall_insulation_mm": repeat(wall_insulation),
            "window_area_m2": np.round(repeat(window_area), 1),
            "window_type": repeat(window_type),
            "floor": repeat(floor),
            "floors_total": repeat(floors_total),
            "external_walls_n": repeat(external_walls_n),
            "attic_insulation": repeat(attic_insulation),
            "floor_base": repeat(floor_base),
            "heating_type": repeat(heating_type),
            "weather_compensation": repeat(weather_compensation),
            "metering_type": repeat(metering_type),
            "indoor_setpoint_c": repeat(indoor_setpoint),
            "work_hours_week": repeat(work_hours_week),
            "work_days_year": repeat(work_days_year),
            "visitors_day": repeat(visitors_day),
            "internal_gains_w_m2": repeat(internal_gains),
            "ventilation_type": repeat(ventilation_type),
        }
    )


# ---------------------------------------------------------------------------
# Загрузка и подготовка
# ---------------------------------------------------------------------------

def load_data(path: Path, encoding: str) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        try:
            return pd.read_csv(path, encoding=encoding)
        except UnicodeDecodeError:
            log("UTF-8 failed, retrying with cp1251")
            return pd.read_csv(path, encoding="cp1251")
    if suffix in (".xlsx", ".xls"):
        return pd.read_excel(path, sheet_name=0)
    if suffix in (".parquet", ".pq"):
        return pd.read_parquet(path)
    raise ValueError(f"Unsupported file type: {suffix}")


def coerce_numeric(s: pd.Series) -> pd.Series:
    if not pd.api.types.is_numeric_dtype(s):
        s = s.astype("string").str.replace(",", ".", regex=False)
    return pd.to_numeric(s, errors="coerce")


def period_year(period: pd.Series) -> pd.Series:
    years = period.astype("string").str.extract(r"(\d{4})", expand=False)
    return pd.to_numeric(years, errors="coerce")


def add_derived(df: pd.DataFrame) -> pd.DataFrame:
    if {"period", "build_year"} <= set(df.columns):
        age = period_year(df["period"]) - coerce_numeric(df["build_year"])
        df["building_age"] = age.where((age >= 0) & (age <= 200))

    if {"period", "retrofit_year"} <= set(df.columns):
        ry = coerce_numeric(df["retrofit_year"]).replace(0, np.nan)
        age = period_year(df["period"]) - ry
        df["years_since_retrofit"] = age.where((age >= 0) & (age <= 150))

    if {"window_area_m2", "heated_volume_m3"} <= set(df.columns):
        vol = coerce_numeric(df["heated_volume_m3"]).replace(0, np.nan)
        df["window_to_volume"] = coerce_numeric(df["window_area_m2"]) / vol

    if {"visitors_day", "floor_area_m2"} <= set(df.columns):
        area = coerce_numeric(df["floor_area_m2"]).replace(0, np.nan)
        df["visitors_per_m2"] = coerce_numeric(df["visitors_day"]) / area

    return df


def prepare(
    df: pd.DataFrame,
    target: str,
    missing_indicators: bool,
) -> tuple[pd.DataFrame, pd.Series, list[str], list[str], dict[str, int]]:
    if target not in df.columns:
        raise KeyError(f"Target column '{target}' not found")

    df = df[df[target].notna()].copy()
    negative = int((df[target] < 0).sum())
    if negative:
        log(f"WARNING: {negative} negative target values clipped to 0")
    df[target] = coerce_numeric(df[target]).clip(lower=0)
    y = df[target].astype(float)

    df = add_derived(df)

    numeric = [c for c in NUMERIC_FEATURES if c in df.columns]
    if "building_age" in df.columns:
        numeric = [c for c in numeric if c != "build_year"] + ["building_age"]
    if "years_since_retrofit" in df.columns:
        numeric = [c for c in numeric if c != "retrofit_year"] + ["years_since_retrofit"]
    for extra in ("window_to_volume", "visitors_per_m2"):
        if extra in df.columns:
            numeric.append(extra)

    categorical = [c for c in CATEGORICAL_FEATURES if c in df.columns]

    # Если категориальная колонка пришла числами с высокой кардинальностью
    # (например, толщина утеплителя в мм) — трактуем её как числовую.
    for col in list(categorical):
        if pd.api.types.is_numeric_dtype(df[col]) and df[col].nunique() > 12:
            categorical.remove(col)
            numeric.append(col)

    # Обратный случай: колонка объявлена числовой, но пришла текстом
    # ("есть/нет", "50 мм" и т.п.) — не теряем её, переводим в категории.
    for col in list(numeric):
        if pd.api.types.is_numeric_dtype(df[col]):
            continue
        parsed = coerce_numeric(df[col])
        valid = int(df[col].notna().sum())
        if valid and parsed.notna().sum() < 0.5 * valid and df[col].nunique() <= 30:
            numeric.remove(col)
            if col not in categorical:
                categorical.append(col)
            log(f"NOTE: column '{col}' is non-numeric, treated as categorical")

    missing = [
        c
        for c in NUMERIC_FEATURES + CATEGORICAL_FEATURES
        if c not in df.columns
    ]
    if missing:
        log(f"WARNING: missing columns skipped: {', '.join(missing)}")
    if not numeric and not categorical:
        raise ValueError("No feature columns found in the dataset")

    for col in numeric:
        df[col] = coerce_numeric(df[col])
    for col in categorical:
        df[col] = df[col].astype("object").where(df[col].notna(), "NA").astype(str)

    if missing_indicators:
        indicators: list[str] = []
        for col in list(numeric):
            rate = float(df[col].isna().mean())
            if 0 < rate <= 0.3 and len(indicators) < 8:
                name = f"{col}__isna"
                df[name] = df[col].isna().astype(np.int8)
                indicators.append(name)
        numeric.extend(indicators)
        if indicators:
            log(f"Added missing indicators: {', '.join(indicators)}")

    features = numeric + categorical
    constraints = {
        col: sign for col, sign in MONOTONE.items() if col in features
    }
    return df, y, features, categorical, constraints


# ---------------------------------------------------------------------------
# Кросс-валидация и метрики
# ---------------------------------------------------------------------------

def make_folds(groups: np.ndarray, n_splits: int, seed: int):
    unique = np.unique(groups)
    n_splits = max(2, n_splits)
    if len(unique) < n_splits:
        n_splits = max(2, len(unique))
        log(f"WARNING: only {len(unique)} groups, using {n_splits} folds")

    if len(unique) < 2:
        log("WARNING: single group, falling back to plain KFold")
        return list(
            KFold(n_splits=n_splits, shuffle=True, random_state=seed).split(groups)
        )

    folds = []
    kf = KFold(n_splits=n_splits, shuffle=True, random_state=seed)
    for train_g, valid_g in kf.split(unique):
        train_mask = np.isin(groups, unique[train_g])
        valid_mask = np.isin(groups, unique[valid_g])
        folds.append((np.flatnonzero(train_mask), np.flatnonzero(valid_mask)))
    return folds


def metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    y_pred = np.clip(y_pred, 0, None)
    out = {
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "r2": float(r2_score(y_true, y_pred)),
    }
    positive = y_true > 0
    out["mape_pct"] = (
        float(
            np.mean(np.abs((y_true[positive] - y_pred[positive]) / y_true[positive]))
            * 100
        )
        if positive.any()
        else float("nan")
    )
    return out


def make_model(args, seed: int, iterations: int, constraints: dict[str, int]):
    params = dict(
        iterations=iterations,
        learning_rate=args.learning_rate,
        depth=args.depth,
        l2_leaf_reg=args.l2_leaf_reg,
        random_seed=seed,
        loss_function=LOSSES[args.loss],
        thread_count=args.threads,
        allow_writing_files=False,
        verbose=False,
    )
    if constraints:
        params["monotone_constraints"] = constraints
    return CatBoostRegressor(**params)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Train CatBoost on Russian Post office heat consumption"
    )
    parser.add_argument("--data", type=Path, help="CSV/XLSX/Parquet with features")
    parser.add_argument("--demo", action="store_true", help="run on synthetic data")
    parser.add_argument("--target", default="heat_gcal")
    parser.add_argument("--group", default="building_id")
    parser.add_argument("--out-dir", type=Path, default=Path("models"))
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--iterations", type=int, default=2000)
    parser.add_argument("--learning-rate", type=float, default=0.05)
    parser.add_argument("--depth", type=int, default=7)
    parser.add_argument("--l2-leaf-reg", type=float, default=6.0)
    parser.add_argument("--early-stopping", type=int, default=100)
    parser.add_argument("--loss", choices=list(LOSSES), default="tweedie")
    parser.add_argument("--threads", type=int, default=-1)
    parser.add_argument("--encoding", default="utf-8-sig")
    parser.add_argument("--sample", type=int, default=0, help="subsample rows for quick runs")
    parser.add_argument("--missing-indicators", action="store_true")
    parser.add_argument("--no-monotone", action="store_true")
    parser.add_argument("--shap", action="store_true", help="save mean |SHAP| (slow)")
    parser.add_argument("--no-oof", action="store_true")
    args = parser.parse_args()

    if not args.data and not args.demo:
        parser.error("--data or --demo is required")

    args.out_dir.mkdir(parents=True, exist_ok=True)

    if args.demo:
        log("Generating synthetic demo data")
        df = make_demo(seed=args.seed)
        args.folds = min(args.folds, 3)
        args.iterations = min(args.iterations, 200)
    else:
        log(f"Loading {args.data}")
        df = load_data(args.data, args.encoding)

    if args.sample and len(df) > args.sample:
        df = df.sample(args.sample, random_state=args.seed).reset_index(drop=True)
        log(f"Subsampled to {len(df)} rows")

    log(f"Rows: {len(df)}, columns: {len(df.columns)}")

    df, y, features, categorical, constraints = prepare(
        df, args.target, args.missing_indicators
    )
    if args.no_monotone:
        constraints = {}

    X = df[features]

    if args.group in df.columns:
        group_col = args.group
    elif "object_id" in df.columns:
        group_col = "object_id"
        log(f"WARNING: group '{args.group}' not found, using object_id")
    else:
        group_col = None
        log(f"WARNING: group '{args.group}' not found, plain KFold")
    groups = (
        df[group_col].astype(str).to_numpy()
        if group_col
        else np.array(["all"] * len(df))
    )

    log(f"Features: {len(features)} ({len(categorical)} categorical)")
    log(f"Target: mean={y.mean():.3f}, median={y.median():.3f}, zeros={(y == 0).mean():.1%}")
    if constraints:
        log(f"Monotone constraints: {constraints}")

    folds = make_folds(groups, args.folds, args.seed)
    oof_pred = np.full(len(df), np.nan)
    best_iterations: list[int] = []
    fold_metrics: list[dict[str, float]] = []

    for fold, (train_idx, valid_idx) in enumerate(folds, start=1):
        train_pool = Pool(
            X.iloc[train_idx], y.iloc[train_idx], cat_features=categorical
        )
        valid_pool = Pool(
            X.iloc[valid_idx], y.iloc[valid_idx], cat_features=categorical
        )
        model = make_model(
            args, args.seed + fold, args.iterations, constraints
        )
        model.fit(
            train_pool,
            eval_set=valid_pool,
            early_stopping_rounds=args.early_stopping,
            use_best_model=True,
        )
        pred = model.predict(valid_pool)
        oof_pred[valid_idx] = pred
        best_iterations.append(int(model.get_best_iteration() or 0))

        m = metrics(y.iloc[valid_idx].to_numpy(), pred)
        m["fold"] = fold
        m["best_iteration"] = best_iterations[-1]
        fold_metrics.append(m)
        log(
            f"Fold {fold}/{len(folds)}: RMSE={m['rmse']:.3f} "
            f"MAE={m['mae']:.3f} R2={m['r2']:.3f} MAPE={m['mape_pct']:.1f}% "
            f"iter={m['best_iteration']}"
        )

    overall = metrics(y.to_numpy(), oof_pred)
    log(
        f"OOF: RMSE={overall['rmse']:.3f} MAE={overall['mae']:.3f} "
        f"R2={overall['r2']:.3f} MAPE={overall['mape_pct']:.1f}%"
    )

    if not args.no_oof:
        oof = pd.DataFrame(
            {
                "y_true": y.to_numpy(),
                "y_pred": np.round(oof_pred, 4),
            }
        )
        for col in ("object_id", "building_id", "period"):
            if col in df.columns:
                oof.insert(0, col, df[col].to_numpy())
        oof_path = args.out_dir / "oof_predictions.csv"
        oof.to_csv(oof_path, index=False)
        log(f"Saved {oof_path}")

    final_iterations = (
        max(50, int(np.mean(best_iterations) * 1.1)) if best_iterations else args.iterations
    )
    log(f"Training final model on all rows, iterations={final_iterations}")
    final_model = make_model(args, args.seed, final_iterations, constraints)
    train_pool = Pool(X, y, cat_features=categorical)
    final_model.fit(train_pool)

    model_path = args.out_dir / "catboost_heat.cbm"
    final_model.save_model(model_path)
    log(f"Saved {model_path}")

    importance = final_model.get_feature_importance(train_pool)
    imp_df = (
        pd.DataFrame({"feature": features, "importance": importance})
        .sort_values("importance", ascending=False)
        .reset_index(drop=True)
    )
    imp_path = args.out_dir / "feature_importance.csv"
    imp_df.to_csv(imp_path, index=False)
    log(f"Saved {imp_path}")
    log("Top features:\n" + imp_df.head(12).to_string(index=False))

    if args.shap:
        log("Computing mean |SHAP| on a sample")
        sample = X.sample(min(len(X), 2000), random_state=args.seed)
        shap_values = final_model.get_feature_importance(
            Pool(sample, cat_features=categorical), type="ShapValues"
        )
        shap_df = (
            pd.DataFrame(
                {
                    "feature": features,
                    "mean_abs_shap": np.abs(shap_values[:, :-1]).mean(axis=0),
                }
            )
            .sort_values("mean_abs_shap", ascending=False)
            .reset_index(drop=True)
        )
        shap_path = args.out_dir / "shap_mean_abs.csv"
        shap_df.to_csv(shap_path, index=False)
        log(f"Saved {shap_path}")

    config = {
        "rows": int(len(df)),
        "features": features,
        "categorical": categorical,
        "monotone_constraints": constraints,
        "loss": LOSSES[args.loss],
        "target": args.target,
        "target_stats": {
            "mean": float(y.mean()),
            "median": float(y.median()),
            "zero_share": float((y == 0).mean()),
            "max": float(y.max()),
        },
        "cv": {"overall": overall, "folds": fold_metrics},
        "final_iterations": final_iterations,
        "params": {
            "learning_rate": args.learning_rate,
            "depth": args.depth,
            "l2_leaf_reg": args.l2_leaf_reg,
            "seed": args.seed,
        },
    }
    config_path = args.out_dir / "run_config.json"
    config_path.write_text(
        json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log(f"Saved {config_path}")
    log("Done")


if __name__ == "__main__":
    main()
