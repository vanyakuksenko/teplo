"""Страница менеджера: паспорта отделений и сравнение расхода с моделью."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
import streamlit as st

import db
import schema
import ui
from model import (
    file_mtime,
    load_model_cached,
    read_run_config,
)
from paths import CONFIG_PATH, MODEL_PATH

st.caption(
    "Паспорта всех отделений и сравнение фактического расхода с ожидаемым "
    "по обученной модели. Список можно отсортировать по перерасходу."
)

model, model_error = load_model_cached(str(MODEL_PATH), file_mtime(MODEL_PATH))
meta = read_run_config(CONFIG_PATH)

with st.expander("Модель прогноза", expanded=model is None):
    if model is None:
        if MODEL_PATH.exists() and model_error:
            st.error(f"Модель не загрузилась: {model_error}")
        else:
            st.warning(
                "Файл модели не найден. Обучите модель командой "
                "`python train_catboost.py --data data.csv` "
                "или загрузите готовый `.cbm` ниже."
            )
    else:
        st.success(f"Модель загружена: {MODEL_PATH.name}")

    if meta:
        cv = meta.get("cv", {}).get("overall", {})
        parts = []
        if meta.get("rows"):
            parts.append(f"{int(meta['rows']):,} строк".replace(",", " "))
        if cv.get("r2") is not None:
            parts.append(f"OOF R² = {float(cv['r2']):.3f}")
        if cv.get("mae") is not None:
            parts.append(f"MAE = {float(cv['mae']):.3f}")
        if parts:
            st.caption(" · ".join(parts))

    with st.form("mgr_model_upload"):
        up1, up2 = st.columns(2)
        model_file = up1.file_uploader(
            "Модель CatBoost (.cbm)",
            type=["cbm"],
            key="mgr_model_file",
        )
        config_file = up2.file_uploader(
            "run_config.json (необязательно)",
            type=["json"],
            key="mgr_config_file",
        )
        upload = st.form_submit_button(
            "Загрузить модель",
            icon=":material/upload:",
            width="stretch",
            key="mgr_model_upload_submit",
        )
    if upload:
        if model_file is None:
            st.error("Выберите файл модели.")
        else:
            MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
            MODEL_PATH.write_bytes(model_file.getbuffer())
            if config_file is not None:
                CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
                CONFIG_PATH.write_bytes(config_file.getbuffer())
            load_model_cached.clear()
            ui.flash("success", "Модель загружена.")
            st.rerun()

readings = db.get_all_readings()
premises = db.list_premises()
names_by_id = (
    dict(zip(premises["object_id"], premises["name"]))
    if not premises.empty
    else {}
)

if model is not None and not readings.empty:
    readings["expected_gcal"] = model.predict(readings)
    readings["delta_gcal"] = readings["actual_gcal"] - readings["expected_gcal"]
    expected = readings["expected_gcal"].where(readings["expected_gcal"] > 0)
    readings["delta_pct"] = readings["delta_gcal"] / expected * 100

tab_compare, tab_passports, tab_weather = st.tabs(
    ["Сравнение расхода", "Паспорта отделений", "Справочник погоды"]
)

with tab_compare:
    if readings.empty:
        st.info(
            "Пока нет ни одного показания счётчика. Их вносит сотрудник "
            "на странице «Отделение»."
        )
    else:
        if model is None:
            st.warning(
                "Ожидаемый расход недоступен без модели — показан только факт."
            )

        f1, f2 = st.columns([1.1, 1.9])
        periods = ["Все периоды"] + db.list_periods()
        period_filter = f1.selectbox(
            "Период",
            periods,
            index=1 if len(periods) > 1 else 0,
            key="mgr_period",
        )
        regions = db.list_regions()
        selected_regions = f2.multiselect(
            "Регионы",
            regions,
            default=regions,
            key="mgr_regions",
            placeholder="Все регионы",
        )

        s1, s2 = st.columns([2.4, 1.0])
        search = s1.text_input(
            "Поиск",
            key="mgr_search",
            placeholder="название, адрес или ID отделения",
            label_visibility="collapsed",
        )
        only_deviation = s2.toggle(
            "Только отклонения > 20%",
            key="mgr_only_dev",
            disabled=model is None,
        )

        view = readings.copy()
        if period_filter != "Все периоды":
            view = view[view["period"] == period_filter]
        if selected_regions:
            view = view[view["region"].isin(selected_regions)]
        if search.strip():
            needle = search.strip()
            haystack = (
                view["name"].fillna("")
                + " "
                + view["address"].fillna("")
                + " "
                + view["object_id"].fillna("")
            )
            view = view[
                haystack.str.contains(needle, case=False, regex=False)
            ]
        if only_deviation and model is not None:
            view = view[view["delta_pct"].abs() > 20]

        if view.empty:
            st.info("По выбранным фильтрам нет данных.")
        else:
            total_actual = float(view["actual_gcal"].sum())
            objects = int(view["object_id"].nunique())

            if model is not None:
                total_expected = float(view["expected_gcal"].sum())
                total_delta = total_actual - total_expected
                delta_pct = (
                    total_delta / total_expected * 100
                    if total_expected
                    else float("nan")
                )
                k1, k2, k3, k4 = st.columns(4)
                k1.metric("Отделений", f"{objects:,}".replace(",", " "))
                k2.metric("Факт, Гкал", ui.fmt_number(total_actual))
                k3.metric("Ожидаемо, Гкал", ui.fmt_number(total_expected))
                k4.metric(
                    "Отклонение",
                    f"{ui.fmt_number(total_delta)} Гкал",
                    delta=f"{delta_pct:+.1f}%",
                    delta_color="inverse",
                )
            else:
                k1, k2 = st.columns(2)
                k1.metric("Отделений", f"{objects:,}".replace(",", " "))
                k2.metric("Факт, Гкал", ui.fmt_number(total_actual))

            if model is not None:
                sort_option = st.segmented_control(
                    "Сортировка",
                    ["Перерасход", "Экономия", "По модулю", "По названию"],
                    default="Перерасход",
                    key="mgr_sort",
                )
                if sort_option == "Перерасход":
                    view = view.sort_values("delta_gcal", ascending=False)
                elif sort_option == "Экономия":
                    view = view.sort_values("delta_gcal", ascending=True)
                elif sort_option == "По модулю":
                    view = view.reindex(
                        view["delta_gcal"].abs().sort_values(
                            ascending=False
                        ).index
                    )
                else:
                    view = view.sort_values(["name", "period"])
            else:
                view = view.sort_values(["name", "period"])

            displayed = view.head(200).copy()
            displayed["metering_label"] = (
                displayed["metering_type"]
                .map(schema.CATEGORY_LABELS["metering_type"])
                .fillna("—")
            )

            table_columns = [
                "object_id",
                "name",
                "address",
                "period",
                "actual_gcal",
                "metering_label",
                "heated_volume_m3",
            ]
            column_config = {
                "object_id": st.column_config.TextColumn("ID", width="small"),
                "name": st.column_config.TextColumn("Отделение", width="medium"),
                "address": st.column_config.TextColumn("Адрес", width="large"),
                "period": st.column_config.TextColumn("Период", width="small"),
                "actual_gcal": st.column_config.NumberColumn(
                    "Факт, Гкал", format="%.3f"
                ),
                "metering_label": st.column_config.TextColumn("Учёт"),
                "heated_volume_m3": st.column_config.NumberColumn(
                    "Объём, м³", format="%.0f"
                ),
            }
            if model is not None:
                table_columns += [
                    "expected_gcal",
                    "delta_gcal",
                    "delta_pct",
                ]
                column_config.update(
                    {
                        "expected_gcal": st.column_config.NumberColumn(
                            "Ожидаемо, Гкал", format="%.3f"
                        ),
                        "delta_gcal": st.column_config.NumberColumn(
                            "Разница, Гкал", format="%+.3f"
                        ),
                        "delta_pct": st.column_config.NumberColumn(
                            "Разница, %", format="%+.1f%%"
                        ),
                    }
                )

            st.caption(
                f"Показаны первые {min(200, len(view))} из {len(view)} строк. "
                "Полный список — в CSV."
            )
            styled = (
                displayed[table_columns].style.map(
                    ui.delta_css, subset=["delta_gcal"]
                )
                if model is not None
                else displayed[table_columns]
            )
            st.dataframe(
                styled,
                hide_index=True,
                column_config=column_config,
                alt="Отделения, отсортированные по разнице фактического и ожидаемого расхода",
            )

            csv = view.drop(
                columns=["reading_id", "created_at"], errors="ignore"
            ).to_csv(index=False)
            st.download_button(
                "Скачать сравнение в CSV",
                data=csv.encode("utf-8-sig"),
                file_name="heat_comparison.csv",
                mime="text/csv",
                icon=":material/download:",
            )

            if model is not None:
                top = (
                    view.reindex(
                        view["delta_gcal"].abs().sort_values(
                            ascending=False
                        ).index
                    )
                    .head(12)
                    .copy()
                )
                top["label"] = top["name"] + " · " + top["period"]
                top["sign"] = np.where(
                    top["delta_gcal"] >= 0, "Перерасход", "Экономия"
                )
                st.subheader("Наибольшие отклонения")
                st.bar_chart(
                    top,
                    x="label",
                    y="delta_gcal",
                    color="sign",
                    horizontal=True,
                    sort="-delta_gcal",
                    height=360,
                    x_label="Отделение",
                    y_label="Факт − ожидаемо, Гкал",
                    alt="Отделения с наибольшим перерасходом или экономией",
                )

            st.subheader("Карточка отделения")
            object_ids = view["object_id"].drop_duplicates().tolist()
            object_labels = [
                f"{names_by_id.get(value, value)} · {value}"
                for value in object_ids
            ]
            label_to_id = dict(zip(object_labels, object_ids))
            selected_label = st.selectbox(
                "Отделение",
                object_labels,
                key="mgr_object_label",
            )
            selected_object = label_to_id[selected_label]
            object_rows = readings[
                readings["object_id"] == selected_object
            ].sort_values("period")
            passport = (
                premises[premises["object_id"] == selected_object]
                .head(1)
                .to_dict("records")
            )
            if passport:
                rows = {}
                for key, label in schema.PASSPORT_LABELS.items():
                    value = passport[0].get(key)
                    if key in schema.CATEGORY_LABELS:
                        value = schema.CATEGORY_LABELS[key].get(value, value)
                    elif key == "weather_compensation":
                        value = "Есть" if value == 1 else "Нет"
                    if isinstance(value, float):
                        value = ui.fmt_number(value, 2)
                    rows[label] = "—" if value is None else str(value)
                st.table(rows, border="horizontal", width="content")

            history = object_rows.copy()
            history["show_expected"] = (
                history["expected_gcal"] if model is not None else np.nan
            )
            history = history.rename(
                columns={
                    "period": "Период",
                    "actual_gcal": "Факт",
                    "show_expected": "Ожидаемо",
                }
            )
            chart_columns = ["Факт"] + (
                ["Ожидаемо"] if model is not None else []
            )
            st.line_chart(
                history,
                x="Период",
                y=chart_columns,
                y_label="Гкал",
                alt="Фактический и ожидаемый расход отделения по месяцам",
            )

            history_table = history[
                ["Период", "Факт"]
                + (["Ожидаемо"] if model is not None else [])
            ].copy()
            st.dataframe(
                history_table,
                hide_index=True,
                alt="История расхода выбранного отделения",
                column_config={
                    "Факт": st.column_config.NumberColumn(format="%.3f"),
                    "Ожидаемо": st.column_config.NumberColumn(format="%.3f"),
                },
            )

with tab_passports:
    st.caption(
        "Все заполненные паспорта. Изменять их может сотрудник отделения."
    )
    if premises.empty:
        st.info("Пока нет ни одного паспорта.")
    else:
        passport_search = st.text_input(
            "Поиск по паспортам",
            key="mgr_passport_search",
            placeholder="название, адрес, регион или ID",
            label_visibility="collapsed",
        )
        table = premises.copy()
        if passport_search.strip():
            needle = passport_search.strip()
            haystack = (
                table["name"].fillna("")
                + " "
                + table["address"].fillna("")
                + " "
                + table["region"].fillna("")
                + " "
                + table["object_id"].fillna("")
            )
            table = table[
                haystack.str.contains(needle, case=False, regex=False)
            ]

        for column in (
            "premises_type",
            "wall_material",
            "window_type",
            "attic_insulation",
            "floor_base",
            "heating_type",
            "metering_type",
            "ventilation_type",
        ):
            table[column] = (
                table[column]
                .map(schema.CATEGORY_LABELS[column])
                .fillna("—")
            )
        table["weather_compensation"] = np.select(
            [table["weather_compensation"] == 1, table["weather_compensation"] == 0],
            ["Есть", "Нет"],
            default="—",
        )
        table["updated_at"] = table["updated_at"].astype(str).str[:16]

        passport_columns = [
            "object_id",
            "name",
            "address",
            "region",
            "premises_type",
            "heated_volume_m3",
            "build_year",
            "wall_material",
            "window_area_m2",
            "heating_type",
            "metering_type",
            "updated_at",
        ]
        st.dataframe(
            table[passport_columns],
            hide_index=True,
            alt="Паспорта всех отделений",
            column_config={
                "object_id": st.column_config.TextColumn("ID", width="small"),
                "name": st.column_config.TextColumn("Отделение", width="medium"),
                "address": st.column_config.TextColumn("Адрес", width="large"),
                "region": st.column_config.TextColumn("Регион"),
                "premises_type": st.column_config.TextColumn("Тип"),
                "heated_volume_m3": st.column_config.NumberColumn(
                    "Объём, м³", format="%.0f"
                ),
                "build_year": st.column_config.NumberColumn(
                    "Год", format="%d"
                ),
                "wall_material": st.column_config.TextColumn("Стены"),
                "window_area_m2": st.column_config.NumberColumn(
                    "Окна, м²", format="%.1f"
                ),
                "heating_type": st.column_config.TextColumn("Отопление"),
                "metering_type": st.column_config.TextColumn("Учёт"),
                "updated_at": st.column_config.TextColumn("Обновлён"),
            },
        )
        st.download_button(
            "Скачать паспорта в CSV",
            data=table[passport_columns].to_csv(index=False).encode("utf-8-sig"),
            file_name="passports.csv",
            mime="text/csv",
            icon=":material/download:",
        )

with tab_weather:
    st.caption(
        "Средние за месяц температура и ветер, а также ГСОП. "
        "Отсюда значения подставляются в показания сотрудников."
    )
    weather = db.list_weather()
    edited_weather = st.data_editor(
        weather,
        num_rows="dynamic",
        hide_index=True,
        key="mgr_weather",
        column_config={
            "period": st.column_config.TextColumn(
                "Период", help="Формат YYYY-MM", width="small"
            ),
            "outdoor_temp_c": st.column_config.NumberColumn(
                "Температура, °C", format="%.1f"
            ),
            "wind_speed_ms": st.column_config.NumberColumn(
                "Ветер, м/с", format="%.1f"
            ),
            "gsop": st.column_config.NumberColumn("ГСОП", format="%.0f"),
        },
        alt="Справочник погоды по периодам",
    )
    if st.button(
        "Сохранить погоду",
        icon=":material/save:",
        type="primary",
        key="mgr_weather_save",
    ):
        rows = []
        invalid = 0
        for record in edited_weather.to_dict("records"):
            period = str(record.get("period") or "").strip()
            if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period):
                invalid += 1
                continue
            rows.append(
                {
                    "period": period,
                    "outdoor_temp_c": pd.to_numeric(
                        record.get("outdoor_temp_c"), errors="coerce"
                    ),
                    "wind_speed_ms": pd.to_numeric(
                        record.get("wind_speed_ms"), errors="coerce"
                    ),
                    "gsop": pd.to_numeric(
                        record.get("gsop"), errors="coerce"
                    ),
                }
            )
        saved = db.upsert_weather_many(rows)
        if "mgr_weather" in st.session_state:
            del st.session_state["mgr_weather"]
        ui.flash("success", f"Сохранено периодов: {saved}.")
        if invalid:
            ui.flash(
                "warning",
                f"Пропущено строк с неверным периодом: {invalid}.",
            )
        st.rerun()
