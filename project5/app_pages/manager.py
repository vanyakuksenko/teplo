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

tab_compare, tab_passports, tab_weather, tab_electricity, tab_water = st.tabs(
    [
        "Сравнение расхода",
        "Паспорта отделений",
        "Справочник погоды",
        "Электричество",
        "Вода",
    ]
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

def show_resource_analytics(
    tab,
    *,
    resource: str,
    actual_column: str,
    estimated_column: str,
    unit: str,
    cost_column: str,
    normalization_column: str,
    normalization_label: str,
    comparison_denominator: str,
) -> None:
    """Show filtered resource analytics, positive-deviation ranking and peers."""
    with tab:
        frame = (
            db.get_all_electricity_readings()
            if resource == "electricity"
            else db.get_all_water_readings()
        )
        if frame.empty:
            st.info(f"Пока нет записей по ресурсу «{unit}».")
            return

        f1, f2 = st.columns(2)
        periods = ["Все периоды"] + sorted(frame["period"].dropna().unique().tolist(), reverse=True)
        period_filter = f1.selectbox("Период", periods, key=f"mgr_{resource}_period")
        available_regions = sorted(frame["region"].dropna().astype(str).unique().tolist())
        region_filter = f2.multiselect(
            "Регионы", available_regions, default=available_regions,
            key=f"mgr_{resource}_regions", placeholder="Все регионы"
        )
        search = st.text_input(
            "Поиск отделения", key=f"mgr_{resource}_search",
            placeholder="название, адрес или ID"
        )

        view = frame.copy()
        if period_filter != "Все периоды":
            view = view[view["period"] == period_filter]
        if region_filter:
            view = view[view["region"].isin(region_filter)]
        if search.strip():
            needle = search.strip()
            text = (
                view["name"].fillna("").astype(str) + " "
                + view["address"].fillna("").astype(str) + " "
                + view["object_id"].fillna("").astype(str)
            )
            view = view[text.str.contains(needle, case=False, regex=False)]

        if view.empty:
            st.info("По выбранным фильтрам данных нет.")
            return

        actual_numeric = pd.to_numeric(view[actual_column], errors="coerce")
        estimated_numeric = pd.to_numeric(view[estimated_column], errors="coerce")
        view[actual_column] = actual_numeric
        view[estimated_column] = estimated_numeric
        view["delta"] = actual_numeric - estimated_numeric
        denominator = estimated_numeric.where(estimated_numeric > 0)
        view["delta_pct"] = view["delta"] / denominator * 100
        view["unit"] = unit
        positive = view["delta"].where(view[actual_column].notna() & (view["delta"] > 0))
        # Cost impact is actual excess multiplied by the stored unit tariff.
        if resource == "electricity":
            tariffs = pd.to_numeric(view["tariff_per_kwh"], errors="coerce")
        else:
            tariffs = pd.to_numeric(view["tariff_per_m3"], errors="coerce")
        view["potential_overrun_cost"] = (positive.clip(lower=0) * tariffs).fillna(0)

        actual_present = view[actual_column].notna()
        actual_sum = float(view.loc[actual_present, actual_column].sum())
        estimate_sum = float(view[estimated_column].sum())
        total_cost = float(pd.to_numeric(view[cost_column], errors="coerce").fillna(0).sum())
        offices_with_readings = int(view.loc[actual_present, "object_id"].nunique())
        overrun_offices = int(view.loc[actual_present & (view["delta"] > 0), "object_id"].nunique())
        potential_overrun_total = float(view["potential_overrun_cost"].sum())
        k1, k2, k3, k4, k5, k6 = st.columns(6)
        k1.metric(
            f"Факт, {unit}",
            ui.fmt_number(actual_sum, 2) if actual_present.any() else "—",
        )
        k2.metric(f"Расчёт, {unit}", ui.fmt_number(estimate_sum, 2))
        k3.metric("Расчётная стоимость", ui.fmt_number(total_cost, 2))
        k4.metric("Отделений с показаниями", f"{offices_with_readings}")
        k5.metric("С перерасходом", f"{overrun_offices}")
        k6.metric("Потенциальная стоимость перерасхода", ui.fmt_number(potential_overrun_total, 2))

        st.caption(
            "Потенциальная стоимость перерасхода рассчитана по тарифу; "
            "это оценка, а не гарантированная экономия."
        )
        table = view[[
            "object_id", "name", "region", actual_column, estimated_column,
            "delta", "delta_pct", "unit", "potential_overrun_cost"
        ]].copy()
        table = table.rename(columns={
            "object_id": "ID", "name": "Отделение", "region": "Регион",
            actual_column: f"Факт, {unit}", estimated_column: f"Расчёт, {unit}",
            "delta": f"Отклонение, {unit}", "delta_pct": "Отклонение, %",
            "unit": "Единица", "potential_overrun_cost": "Потенциальная стоимость перерасхода",
        })
        st.dataframe(
            table, hide_index=True,
            column_config={
                f"Факт, {unit}": st.column_config.NumberColumn(format="%.2f"),
                f"Расчёт, {unit}": st.column_config.NumberColumn(format="%.2f"),
                f"Отклонение, {unit}": st.column_config.NumberColumn(format="%+.2f"),
                "Отклонение, %": st.column_config.NumberColumn(format="%+.1f%%"),
                "Потенциальная стоимость перерасхода": st.column_config.NumberColumn(format="%.2f"),
            },
            alt=f"Показания и расчёты по {unit}"
        )
        st.download_button(
            f"Скачать данные по {unit} в CSV",
            data=table.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"{resource}_analytics.csv", mime="text/csv",
            key=f"mgr_{resource}_csv"
        )

        chart = view[view[actual_column].notna()].copy()
        if not chart.empty:
            chart["label"] = chart["name"].astype(str) + " · " + chart["period"].astype(str)
            chart_view = chart[["label", actual_column, estimated_column]].set_index("label")
            chart_view = chart_view.rename(columns={actual_column: "Факт", estimated_column: "Расчёт"})
            st.subheader("Факт и расчёт")
            st.bar_chart(chart_view.head(100), y_label=unit)
            ranking = chart[chart["delta"] > 0].sort_values("delta", ascending=False).head(10)
            if not ranking.empty:
                st.subheader("Наибольшее положительное отклонение")
                ranking = ranking.assign(label=ranking["name"].astype(str) + " · " + ranking["period"].astype(str))
                st.bar_chart(ranking.set_index("label")[["delta"]], y_label=unit)

        st.subheader("Сравнение с аналогичными отделениями")
        # Peer comparison is strictly actual-only and uses the selected single period.
        if period_filter == "Все периоды":
            st.info("Для сравнения аналогов выберите один период.")
        else:
            _show_peer_comparison(
                frame=frame,
                view=view,
                period=period_filter,
                actual_column=actual_column,
                resource=resource,
                normalization_label=normalization_label,
                comparison_denominator=comparison_denominator,
            )


def _show_peer_comparison(
    *, frame: pd.DataFrame, view: pd.DataFrame, period: str,
    actual_column: str, resource: str, normalization_label: str,
    comparison_denominator: str,
) -> None:
        """Render actual-only median peer comparison for a selected office."""
        candidate_rows = view[view[actual_column].notna()]
        if candidate_rows.empty:
            st.info("В отфильтрованных данных нет фактических показаний для выбора аналога.")
            return
        unique_candidates = candidate_rows.drop_duplicates("object_id")
        peer_object_labels = [
            f"{row['name']} · {row['object_id']}"
            for _, row in unique_candidates.iterrows()
        ]
        peer_label_to_id = dict(zip(peer_object_labels, unique_candidates["object_id"].tolist()))
        selected_peer_label = st.selectbox(
            "Отделение для сравнения", peer_object_labels,
            key=f"mgr_{resource}_peer_object"
        )
        selected_object_id = peer_label_to_id[selected_peer_label]
        selected_row = candidate_rows[candidate_rows["object_id"] == selected_object_id].iloc[0]
        premise_type = selected_row.get("premises_type")
        if not premise_type:
            st.info("Для группы аналогов нужен тип объекта.")
            return
        peers = frame[
            (frame["period"] == period)
            & (frame["premises_type"] == premise_type)
            & frame[actual_column].notna()
        ].copy()
        if resource == "electricity":
            peers["floor_area_m2"] = pd.to_numeric(peers["floor_area_m2"], errors="coerce")
            peers = peers[peers["floor_area_m2"] > 0].copy()
            peers["normalized_actual"] = peers[actual_column] / peers["floor_area_m2"]
        else:
            peers[comparison_denominator] = pd.to_numeric(peers[comparison_denominator], errors="coerce")
            peers["working_days"] = pd.to_numeric(peers["working_days"], errors="coerce")
            denominator_values = peers[comparison_denominator] * peers["working_days"]
            peers = peers[denominator_values > 0].copy()
            peers["normalized_actual"] = peers[actual_column] / denominator_values.loc[peers.index]
        peers = peers.drop_duplicates("object_id")
        chosen_region = selected_row.get("region")
        regional_peers = peers[peers["region"] == chosen_region] if pd.notna(chosen_region) else peers.iloc[0:0]
        if len(regional_peers) >= 5:
            peers = regional_peers.copy()
            region_desc = f", регион {chosen_region}"
        else:
            region_desc = ", все регионы (региональная группа меньше 5)"
        if len(peers) < 5:
            st.info("Недостаточно фактических данных для сравнения")
        else:
            selected_peer = peers[peers["object_id"] == selected_object_id]
            if selected_peer.empty:
                st.info("Для выбранного отделения нет фактического значения с достаточными данными для нормировки.")
            else:
                median_value = float(peers["normalized_actual"].median())
                st.metric(f"Медиана группы, {normalization_label}", ui.fmt_number(median_value, 3))
                st.caption(
                    f"Фактическая медиана по {len(peers)} отделениям; период {period}; "
                    f"тип объекта {premise_type}{region_desc}. Сравнение использует только факты."
                )


show_resource_analytics(
        tab_electricity,
        resource="electricity",
        actual_column="actual_kwh",
        estimated_column="estimated_kwh",
        unit="кВт·ч",
        cost_column="estimated_cost",
        normalization_column="floor_area_m2",
        normalization_label="кВт·ч/м²",
        comparison_denominator="visitors_per_day",
    )

show_resource_analytics(
        tab_water,
        resource="water",
        actual_column="actual_m3",
        estimated_column="estimated_m3",
        unit="м³",
        cost_column="estimated_cost",
        normalization_column="visitors_per_day",
        normalization_label="м³/посетителя",
        comparison_denominator="visitors_per_day",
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
