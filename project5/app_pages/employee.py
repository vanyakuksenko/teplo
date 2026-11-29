"""Страница сотрудника отделения: паспорт помещения и показания счётчика."""

from __future__ import annotations

import calendar
import json

import pandas as pd
import streamlit as st

import db
import schema
import ui
from calculations.electricity import calculate_electricity
from calculations.water import calculate_water
from model import file_mtime, load_model_cached
from paths import MODEL_PATH

NEW = "__new__"

pending = st.session_state.get("emp_pending")
if pending:
    st.session_state["emp_filter"] = pending
    st.session_state["emp_selected_id"] = pending
    st.session_state["emp_pending"] = None
    if "emp_object_choice" in st.session_state:
        del st.session_state["emp_object_choice"]

st.caption(
    "Паспорт помещения и фактический расход тепла за месяц. "
    "Данные попадают в общую базу для сравнения с ожидаемым расходом."
)

model, model_error = load_model_cached(str(MODEL_PATH), file_mtime(MODEL_PATH))

premises = db.list_premises()
names = (
    dict(zip(premises["object_id"], premises["name"]))
    if not premises.empty
    else {}
)

filter_text = st.text_input(
    "Поиск отделения",
    key="emp_filter",
    placeholder="ID, название или адрес",
    label_visibility="collapsed",
)
if not premises.empty and filter_text.strip():
    needle = filter_text.strip()
    haystack = (
        premises["object_id"].fillna("")
        + " "
        + premises["name"].fillna("")
        + " "
        + premises["address"].fillna("")
    )
    filtered = premises[
        haystack.str.contains(needle, case=False, regex=False)
    ].head(200)
elif not premises.empty:
    filtered = premises.head(200)
else:
    filtered = premises

if not premises.empty and filtered.empty:
    st.warning("Ничего не найдено. Можно создать новое отделение.")
elif len(filtered) < len(premises):
    st.caption(
        f"Показаны первые {len(filtered)} из {len(premises)}. "
        "Уточните поиск, если нужного отделения нет в списке."
    )

options = [NEW] + filtered["object_id"].tolist()
option_labels = ["Новое отделение"] + [
    f"{names.get(object_id, object_id)} · {object_id}"
    for object_id in options[1:]
]
label_to_id = dict(zip(option_labels, options))

current_id = st.session_state.get("emp_selected_id", NEW)
if current_id not in options:
    current_id = NEW
current_label = next(
    label for label, object_id in label_to_id.items() if object_id == current_id
)
if st.session_state.get("emp_object_choice") not in option_labels:
    if "emp_object_choice" in st.session_state:
        del st.session_state["emp_object_choice"]

selected_label = st.selectbox(
    "Отделение",
    option_labels,
    index=option_labels.index(current_label),
    key="emp_object_choice",
)
selected = label_to_id[selected_label]
st.session_state["emp_selected_id"] = selected
row = db.get_premises(selected) if selected != NEW else None


def text_value(column: str) -> str:
    raw = row.get(column) if row else None
    return "" if raw is None else str(raw)


def cat_value(column: str):
    raw = row.get(column) if row else None
    return raw if raw is not None else schema.DEFAULTS[column]


def numeric(column: str, default: float, minimum: float, maximum: float) -> float:
    raw = row.get(column) if row else None
    try:
        value = float(raw) if raw is not None else float(default)
    except (TypeError, ValueError):
        value = float(default)
    return min(max(value, minimum), maximum)


form_key = f"emp_passport_{selected}"
with st.form(form_key):
    st.subheader("Идентификация")
    col_id, col_name, col_region = st.columns(3)
    if selected == NEW:
        object_id = col_id.text_input(
            "ID отделения",
            key=f"{form_key}_id",
            placeholder="например, 7700000001",
        )
    else:
        col_id.text_input(
            "ID отделения",
            value=selected,
            disabled=True,
            key=f"{form_key}_id",
        )
        object_id = selected
    name = col_name.text_input(
        "Название", value=text_value("name"), key=f"{form_key}_name"
    )
    region = col_region.text_input(
        "Регион", value=text_value("region"), key=f"{form_key}_region"
    )
    address = st.text_input(
        "Адрес", value=text_value("address"), key=f"{form_key}_address"
    )

    st.subheader("Здание")
    r1 = st.columns(3)
    premises_type = ui.category_select(
        "Тип помещения",
        "premises_type",
        cat_value("premises_type"),
        key=f"{form_key}_type",
        container=r1[0],
    )
    heated_volume = r1[1].number_input(
        "Отапливаемый объём, м³",
        min_value=1.0,
        max_value=100000.0,
        value=numeric("heated_volume_m3", 150.0, 1.0, 100000.0),
        step=1.0,
        format="%.1f",
        key=f"{form_key}_volume",
    )
    build_year = int(
        r1[2].number_input(
            "Год постройки",
            min_value=1800,
            max_value=2100,
            value=int(numeric("build_year", 1980, 1800, 2100)),
            step=1,
            key=f"{form_key}_build_year",
        )
    )

    r2 = st.columns(3)
    retrofit_year = int(
        r2[0].number_input(
            "Год капремонта",
            min_value=0,
            max_value=2100,
            value=int(numeric("retrofit_year", 0, 0, 2100)),
            step=1,
            help="0 — капитального ремонта не было",
            key=f"{form_key}_retrofit",
        )
    )
    wall_material = ui.category_select(
        "Материал стен",
        "wall_material",
        cat_value("wall_material"),
        key=f"{form_key}_material",
        container=r2[1],
    )
    wall_thickness = r2[2].number_input(
        "Толщина стен, м",
        min_value=0.0,
        max_value=3.0,
        value=numeric("wall_thickness_m", 0.5, 0.0, 3.0),
        step=0.01,
        format="%.2f",
        key=f"{form_key}_thickness",
    )

    r3 = st.columns(3)
    wall_insulation = r3[0].number_input(
        "Утеплитель, мм",
        min_value=0.0,
        max_value=500.0,
        value=numeric("wall_insulation_mm", 0.0, 0.0, 500.0),
        step=10.0,
        format="%.0f",
        key=f"{form_key}_insulation",
    )
    window_area = r3[1].number_input(
        "Площадь окон, м²",
        min_value=0.0,
        max_value=10000.0,
        value=numeric("window_area_m2", 15.0, 0.0, 10000.0),
        step=0.5,
        format="%.1f",
        key=f"{form_key}_window_area",
    )
    window_type = ui.category_select(
        "Тип окон",
        "window_type",
        cat_value("window_type"),
        key=f"{form_key}_window_type",
        container=r3[2],
    )

    r4 = st.columns(3)
    floor = int(
        r4[0].number_input(
            "Этаж",
            min_value=1,
            max_value=100,
            value=int(numeric("floor", 1, 1, 100)),
            step=1,
            key=f"{form_key}_floor",
        )
    )
    floors_total = int(
        r4[1].number_input(
            "Этажей в здании",
            min_value=1,
            max_value=100,
            value=int(numeric("floors_total", 2, 1, 100)),
            step=1,
            key=f"{form_key}_floors",
        )
    )
    external_walls = int(
        r4[2].number_input(
            "Наружных стен",
            min_value=1,
            max_value=4,
            value=int(numeric("external_walls_n", 2, 1, 4)),
            step=1,
            key=f"{form_key}_external_walls",
        )
    )

    r5 = st.columns(3)
    floor_area = r5[0].number_input(
        "Площадь помещения, м²",
        min_value=0.0,
        max_value=100000.0,
        value=numeric("floor_area_m2", 0.0, 0.0, 100000.0),
        step=1.0,
        format="%.1f",
        help="0 — неизвестно",
        key=f"{form_key}_floor_area",
    )
    attic_insulation = ui.category_select(
        "Утепление чердака",
        "attic_insulation",
        cat_value("attic_insulation"),
        key=f"{form_key}_attic",
        container=r5[1],
    )
    floor_base = ui.category_select(
        "Конструкция пола",
        "floor_base",
        cat_value("floor_base"),
        key=f"{form_key}_floor_base",
        container=r5[2],
    )

    st.subheader("Отопление и режим")
    r6 = st.columns(3)
    heating_type = ui.category_select(
        "Система отопления",
        "heating_type",
        cat_value("heating_type"),
        key=f"{form_key}_heating",
        container=r6[0],
    )
    weather_compensation = ui.category_select(
        "Погодное регулирование",
        "weather_compensation",
        cat_value("weather_compensation"),
        key=f"{form_key}_weather_comp",
        container=r6[1],
    )
    metering_type = ui.category_select(
        "Способ учёта",
        "metering_type",
        cat_value("metering_type"),
        key=f"{form_key}_metering",
        container=r6[2],
    )

    r7 = st.columns(3)
    indoor_setpoint = r7[0].number_input(
        "Уставка температуры, °C",
        min_value=10.0,
        max_value=30.0,
        value=numeric("indoor_setpoint_c", 20.0, 10.0, 30.0),
        step=0.5,
        format="%.1f",
        key=f"{form_key}_setpoint",
    )
    work_hours = r7[1].number_input(
        "Часов работы в неделю",
        min_value=1.0,
        max_value=168.0,
        value=numeric("work_hours_week", 40.0, 1.0, 168.0),
        step=1.0,
        format="%.0f",
        key=f"{form_key}_work_hours",
    )
    work_days = r7[2].number_input(
        "Дней работы в году",
        min_value=1.0,
        max_value=365.0,
        value=numeric("work_days_year", 300.0, 1.0, 365.0),
        step=1.0,
        format="%.0f",
        key=f"{form_key}_work_days",
    )

    r8 = st.columns(3)
    visitors = r8[0].number_input(
        "Посетителей в сутки",
        min_value=0.0,
        max_value=100000.0,
        value=numeric("visitors_day", 80.0, 0.0, 100000.0),
        step=1.0,
        format="%.0f",
        key=f"{form_key}_visitors",
    )
    internal_gains = r8[1].number_input(
        "Теплопоступления, Вт/м²",
        min_value=0.0,
        max_value=200.0,
        value=numeric("internal_gains_w_m2", 15.0, 0.0, 200.0),
        step=1.0,
        format="%.1f",
        key=f"{form_key}_gains",
    )
    ventilation_type = ui.category_select(
        "Тип вентиляции",
        "ventilation_type",
        cat_value("ventilation_type"),
        key=f"{form_key}_ventilation",
        container=r8[2],
    )

    submitted = st.form_submit_button(
        "Сохранить паспорт",
        type="primary",
        icon=":material/save:",
        width="stretch",
        key=f"{form_key}_submit",
    )

if submitted:
    errors: list[str] = []
    object_id = object_id.strip()
    name = name.strip()
    if not object_id:
        errors.append("Укажите ID отделения.")
    if not name:
        errors.append("Укажите название отделения.")
    if heated_volume <= 0:
        errors.append("Отапливаемый объём должен быть больше нуля.")
    if selected == NEW and object_id and db.get_premises(object_id):
        errors.append(f"Отделение с ID {object_id} уже существует.")
    if errors:
        for error in errors:
            st.error(error)
    else:
        db.upsert_premises(
            {
                "object_id": object_id,
                "name": name,
                "address": address.strip() or None,
                "region": region.strip() or None,
                "premises_type": premises_type,
                "heated_volume_m3": heated_volume,
                "build_year": build_year,
                "retrofit_year": retrofit_year or None,
                "wall_material": wall_material,
                "wall_thickness_m": wall_thickness,
                "wall_insulation_mm": wall_insulation,
                "window_area_m2": window_area,
                "window_type": window_type,
                "floor": floor,
                "floors_total": floors_total,
                "external_walls_n": external_walls,
                "attic_insulation": attic_insulation,
                "floor_base": floor_base,
                "heating_type": heating_type,
                "weather_compensation": int(weather_compensation),
                "metering_type": metering_type,
                "indoor_setpoint_c": indoor_setpoint,
                "work_hours_week": work_hours,
                "work_days_year": work_days,
                "visitors_day": visitors,
                "internal_gains_w_m2": internal_gains,
                "ventilation_type": ventilation_type,
                "floor_area_m2": floor_area or None,
            }
        )
        st.session_state["emp_pending"] = object_id
        ui.flash("success", "Паспорт сохранён.")
        st.rerun()

if selected == NEW:
    st.info("Сохраните паспорт, чтобы вносить показания счётчика.")
    st.stop()

st.divider()
st.subheader("Показания счётчика")

if model is None:
    if MODEL_PATH.exists() and model_error:
        st.error(f"Модель не загрузилась: {model_error}")
    else:
        st.info(
            "Ожидаемый расход пока не рассчитывается: файл модели не найден. "
            "Обучите модель или загрузите её на странице менеджера."
        )

period_options = sorted(
    set(ui.recent_periods(24)) | set(db.list_periods()),
    reverse=True,
)
period = st.selectbox(
    "Месяц показаний",
    period_options,
    key=f"emp_period_{selected}",
)
existing = db.get_reading(selected, period)
weather = db.get_weather(period)
weather_ready = weather is not None and all(
    weather.get(key) is not None for key in schema.WEATHER_DEFAULTS
)

if existing:
    st.caption(f"За {period} уже внесено: {existing['actual_gcal']:.3f} Гкал.")

reading_key = f"emp_reading_{selected}_{period}"
with st.form(reading_key):
    actual = st.number_input(
        "Фактический расход, Гкал",
        min_value=0.0,
        max_value=100000.0,
        value=float(existing["actual_gcal"]) if existing else 0.0,
        step=0.001,
        format="%.3f",
        key=f"{reading_key}_actual",
    )

    if weather_ready:
        st.caption(
            f"Погода за {period}: температура "
            f"{weather['outdoor_temp_c']:.1f} °C, ветер "
            f"{weather['wind_speed_ms']:.1f} м/с, ГСОП {weather['gsop']:.0f}. "
            "Значения берутся из справочника погоды."
        )
        outdoor_temp = float(weather["outdoor_temp_c"])
        wind_speed = float(weather["wind_speed_ms"])
        gsop = float(weather["gsop"])
    else:
        st.caption(
            "Погоды за этот месяц нет в справочнике — заполните поля вручную. "
            "Справочник ведётся на странице менеджера."
        )
        rc1, rc2, rc3 = st.columns(3)
        outdoor_temp = rc1.number_input(
            "Температура, °C",
            min_value=-60.0,
            max_value=40.0,
            value=float(
                existing["outdoor_temp_c"]
                if existing and existing["outdoor_temp_c"] is not None
                else schema.WEATHER_DEFAULTS["outdoor_temp_c"]
            ),
            step=0.1,
            format="%.1f",
            key=f"{reading_key}_temp",
        )
        wind_speed = rc2.number_input(
            "Ветер, м/с",
            min_value=0.0,
            max_value=50.0,
            value=float(
                existing["wind_speed_ms"]
                if existing and existing["wind_speed_ms"] is not None
                else schema.WEATHER_DEFAULTS["wind_speed_ms"]
            ),
            step=0.1,
            format="%.1f",
            key=f"{reading_key}_wind",
        )
        gsop = rc3.number_input(
            "ГСОП",
            min_value=0.0,
            max_value=20000.0,
            value=float(
                existing["gsop"]
                if existing and existing["gsop"] is not None
                else schema.WEATHER_DEFAULTS["gsop"]
            ),
            step=100.0,
            format="%.0f",
            key=f"{reading_key}_gsop",
        )

    note = st.text_input(
        "Примечание",
        value=(existing.get("note") or "") if existing else "",
        key=f"{reading_key}_note",
        placeholder="необязательно",
    )

    reading_submitted = st.form_submit_button(
        "Сохранить показание",
        type="primary",
        icon=":material/thermostat:",
        width="stretch",
        key=f"{reading_key}_submit",
    )

if reading_submitted:
    db.save_reading(
        {
            "object_id": selected,
            "period": period,
            "actual_gcal": actual,
            "outdoor_temp_c": outdoor_temp,
            "wind_speed_ms": wind_speed,
            "gsop": gsop,
            "note": note.strip() or None,
        }
    )
    ui.flash("success", f"Показание за {period} сохранено.")
    st.rerun()

history = db.get_readings_for_object(selected)
if history.empty:
    st.info("По этому отделению пока нет показаний тепла.")
else:
    data = history.copy()
    if model is not None:
        data["expected_gcal"] = model.predict(data)
        data["delta_gcal"] = data["actual_gcal"] - data["expected_gcal"]
        expected = data["expected_gcal"].where(data["expected_gcal"] > 0)
        data["delta_pct"] = data["delta_gcal"] / expected * 100

    data = data.sort_values("period", ascending=False).head(12)
    columns = ["period", "actual_gcal"]
    if model is not None:
        columns += ["expected_gcal", "delta_gcal", "delta_pct"]

    st.markdown("**Последние показания тепла**")
    st.dataframe(
        data[columns],
        hide_index=True,
        alt="Последние показания отделения и их отклонение от модели",
        column_config={
            "period": st.column_config.TextColumn("Период"),
            "actual_gcal": st.column_config.NumberColumn("Факт, Гкал", format="%.3f"),
            "expected_gcal": st.column_config.NumberColumn(
                "Ожидаемо, Гкал", format="%.3f"
            ),
            "delta_gcal": st.column_config.NumberColumn(
                "Разница, Гкал", format="%.3f"
            ),
            "delta_pct": st.column_config.NumberColumn("Разница, %", format="%.1f%%"),
        },
    )

st.divider()
st.subheader("Другие ресурсы")
resource_tabs = st.tabs(["Электричество", "Вода"])

with resource_tabs[0]:
    st.caption(
        "Расчётное потребление по введённому оборудованию — оценка, не показание счётчика."
    )
    saved_equipment = [
        item for item in db.get_electricity_equipment(selected)
        if item.get("active", 1)
    ]
    equipment_key = f"emp_electricity_equipment_{selected}"
    if equipment_key not in st.session_state:
        st.session_state[equipment_key] = pd.DataFrame(
            [
                {"name": item["name"], "power_w": item["power_w"],
                 "quantity": item["quantity"], "hours_per_day": item["hours_per_day"],
                 "load_factor": item["load_factor"]}
                for item in saved_equipment
            ],
            columns=["name", "power_w", "quantity", "hours_per_day", "load_factor"],
        )
    edited_equipment = st.data_editor(
        st.session_state[equipment_key],
        num_rows="dynamic",
        hide_index=True,
        key=f"{equipment_key}_editor",
        column_config={
            "name": st.column_config.TextColumn("Прибор", required=True),
            "power_w": st.column_config.NumberColumn("Мощность, Вт", min_value=0.0, step=10.0),
            "quantity": st.column_config.NumberColumn("Количество", min_value=0, step=1),
            "hours_per_day": st.column_config.NumberColumn("Часов за календарный день", min_value=0.0, step=0.5),
            "load_factor": st.column_config.NumberColumn("Коэффициент нагрузки", min_value=0.0, max_value=1.0, step=0.05),
        },
        column_order=["name", "power_w", "quantity", "hours_per_day", "load_factor"],
    )
    st.caption("Добавляйте строки для новых приборов; удаляйте строку через управление строкой таблицы.")

    electric_record = db.get_electricity_reading(selected, period)
    days_default = (
        int(electric_record["days"]) if electric_record
        else calendar.monthrange(int(period[:4]), int(period[5:7]))[1]
    )
    with st.form(f"emp_electricity_form_{selected}_{period}"):
        st.markdown("**Параметры периода и счётчика**")
        e1, e2, e3 = st.columns(3)
        electricity_days = int(e1.number_input(
            "Дней периода", min_value=0, max_value=31, value=days_default,
            step=1, key=f"elec_days_{selected}_{period}"
        ))
        tariff_kwh = e2.number_input(
            "Тариф за кВт·ч", min_value=0.0,
            value=float(electric_record["tariff_per_kwh"]) if electric_record else 0.0,
            step=0.01, key=f"elec_tariff_{selected}_{period}"
        )
        meter_start_e = e3.number_input(
            "Начальное показание, кВт·ч", min_value=0.0,
            value=float(electric_record["meter_start"] or 0.0) if electric_record else 0.0,
            step=0.1, key=f"elec_start_{selected}_{period}"
        )
        e4, e5 = st.columns(2)
        meter_end_e = e4.number_input(
            "Конечное показание, кВт·ч", min_value=0.0,
            value=float(electric_record["meter_end"] or 0.0) if electric_record else 0.0,
            step=0.1, key=f"elec_end_{selected}_{period}"
        )
        has_electric_meter = e5.checkbox(
            "Внести показания счётчика", value=bool(electric_record and electric_record["meter_start"] is not None),
            key=f"elec_has_meter_{selected}_{period}",
            help="Если отключено, фактическое потребление будет сохранено как отсутствующее."
        )
        note_e = st.text_input(
            "Примечание", value=(electric_record.get("note") or "") if electric_record else "",
            key=f"elec_note_{selected}_{period}"
        )
        save_electricity = st.form_submit_button("Рассчитать и сохранить", type="primary")

    if save_electricity:
        try:
            appliances = []
            for _, item in edited_equipment.iterrows():
                if pd.isna(item.get("name")) or not str(item.get("name")).strip():
                    continue
                quantity_value = float(item["quantity"])
                if not quantity_value.is_integer():
                    raise ValueError("Количество каждого прибора должно быть целым числом.")
                appliances.append({
                    "name": str(item["name"]).strip(),
                    "power_w": float(item["power_w"]),
                    "quantity": int(quantity_value),
                    "hours_per_day": float(item["hours_per_day"]),
                    "load_factor": float(item["load_factor"]),
                })
            if has_electric_meter and meter_end_e < meter_start_e:
                raise ValueError("Конечное показание счётчика меньше начального.")
            estimate = calculate_electricity(appliances, electricity_days, tariff_kwh)
            db.save_electricity_equipment(selected, appliances)
            db.save_electricity_reading({
                "object_id": selected,
                "period": period,
                "days": electricity_days,
                "appliances": appliances,
                "meter_start": meter_start_e if has_electric_meter else None,
                "meter_end": meter_end_e if has_electric_meter else None,
                "estimated_kwh": estimate["total_kwh"],
                "tariff_per_kwh": tariff_kwh,
                "estimated_cost": estimate["estimated_cost"],
                "note": note_e.strip() or None,
            })
            st.session_state.pop(equipment_key, None)
            ui.flash("success", f"Электричество за {period} рассчитано и сохранено.")
            st.rerun()
        except (ValueError, TypeError, KeyError) as exc:
            st.error(str(exc))

    if electric_record:
        try:
            snapshot = json.loads(electric_record["appliances_json"])
            saved_estimate = calculate_electricity(
                snapshot, electric_record["days"], electric_record["tariff_per_kwh"]
            )
            st.markdown("**Расчётная оценка**")
            m1, m2 = st.columns(2)
            m1.metric("Оценка потребления", f"{electric_record['estimated_kwh']:.2f} кВт·ч")
            m2.metric("Расчётная стоимость", f"{electric_record['estimated_cost']:.2f}")
            st.dataframe(pd.DataFrame(saved_estimate["breakdown"]), hide_index=True,
                         column_config={"consumption_kwh": st.column_config.NumberColumn("Расчёт, кВт·ч", format="%.2f")})
            st.markdown("**Фактическое потребление по счётчику**")
            if electric_record["actual_kwh"] is None:
                st.info("Показания счётчика не внесены; фактическое потребление неизвестно.")
            else:
                st.metric("Факт", f"{electric_record['actual_kwh']:.2f} кВт·ч")
                delta_e = electric_record["actual_kwh"] - electric_record["estimated_kwh"]
                st.metric("Факт − расчёт", f"{delta_e:+.2f} кВт·ч")
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            st.warning(f"Не удалось показать сохранённый расчёт электричества: {exc}")
    else:
        st.info("Для выбранного месяца расчёт электричества ещё не сохранён.")

with resource_tabs[1]:
    st.caption("Оценка формируется только из введённых вами расходов; это не показание счётчика.")
    water_record = db.get_water_reading(selected, period)
    with st.form(f"emp_water_form_{selected}_{period}"):
        st.markdown("**Исходные параметры водопотребления**")
        wc1, wc2, wc3 = st.columns(3)
        visitors_day_water = wc1.number_input(
            "Посетителей в день", min_value=0.0,
            value=float(water_record["visitors_per_day"]) if water_record else 0.0,
            step=1.0, key=f"water_visitors_{selected}_{period}"
        )
        employees_water = int(wc2.number_input(
            "Сотрудников", min_value=0, value=int(water_record["employees"]) if water_record else 0,
            step=1, key=f"water_employees_{selected}_{period}"
        ))
        working_days_water = int(wc3.number_input(
            "Рабочих дней", min_value=0, max_value=31,
            value=int(water_record["working_days"]) if water_record else days_default,
            step=1, key=f"water_days_{selected}_{period}"
        ))
        wc4, wc5, wc6 = st.columns(3)
        liters_visitor = wc4.number_input(
            "Литров на посетителя", min_value=0.0,
            value=float(water_record["liters_per_visitor"]) if water_record else 0.0,
            step=0.5, key=f"water_lpv_{selected}_{period}"
        )
        liters_employee = wc5.number_input(
            "Литров на сотрудника за рабочий день", min_value=0.0,
            value=float(water_record["liters_per_employee_day"]) if water_record else 0.0,
            step=0.5, key=f"water_lpe_{selected}_{period}"
        )
        cleaning_count = int(wc6.number_input(
            "Количество уборок", min_value=0,
            value=int(water_record["cleaning_count"]) if water_record else 0,
            step=1, key=f"water_cleaning_count_{selected}_{period}"
        ))
        wc7, wc8, wc9 = st.columns(3)
        liters_cleaning = wc7.number_input(
            "Литров на одну уборку", min_value=0.0,
            value=float(water_record["liters_per_cleaning"]) if water_record else 0.0,
            step=1.0, key=f"water_lpc_{selected}_{period}"
        )
        tariff_m3 = wc8.number_input(
            "Тариф за м³", min_value=0.0,
            value=float(water_record["tariff_per_m3"]) if water_record else 0.0,
            step=0.01, key=f"water_tariff_{selected}_{period}"
        )
        has_water_meter = wc9.checkbox(
            "Внести показания счётчика", value=bool(water_record and water_record["meter_start"] is not None),
            key=f"water_has_meter_{selected}_{period}"
        )
        wm1, wm2 = st.columns(2)
        meter_start_w = wm1.number_input(
            "Начальное показание, м³", min_value=0.0,
            value=float(water_record["meter_start"] or 0.0) if water_record else 0.0,
            step=0.01, key=f"water_start_{selected}_{period}"
        )
        meter_end_w = wm2.number_input(
            "Конечное показание, м³", min_value=0.0,
            value=float(water_record["meter_end"] or 0.0) if water_record else 0.0,
            step=0.01, key=f"water_end_{selected}_{period}"
        )
        note_w = st.text_input(
            "Примечание", value=(water_record.get("note") or "") if water_record else "",
            key=f"water_note_{selected}_{period}"
        )
        save_water = st.form_submit_button("Рассчитать и сохранить", type="primary")

    if save_water:
        try:
            if has_water_meter and meter_end_w < meter_start_w:
                raise ValueError("Конечное показание счётчика меньше начального.")
            estimate_water = calculate_water(
                visitors_per_day=visitors_day_water,
                employees=employees_water,
                working_days=working_days_water,
                liters_per_visitor=liters_visitor,
                liters_per_employee_day=liters_employee,
                cleaning_count=cleaning_count,
                liters_per_cleaning=liters_cleaning,
                tariff_per_m3=tariff_m3,
            )
            db.save_water_reading({
                "object_id": selected,
                "period": period,
                "visitors_per_day": visitors_day_water,
                "employees": employees_water,
                "working_days": working_days_water,
                "liters_per_visitor": liters_visitor,
                "liters_per_employee_day": liters_employee,
                "cleaning_count": cleaning_count,
                "liters_per_cleaning": liters_cleaning,
                "tariff_per_m3": tariff_m3,
                "meter_start": meter_start_w if has_water_meter else None,
                "meter_end": meter_end_w if has_water_meter else None,
                "estimated_m3": estimate_water["total_m3"],
                "estimated_cost": estimate_water["estimated_cost"],
                "visitor_consumption_m3": estimate_water["visitor_consumption_m3"],
                "employee_consumption_m3": estimate_water["employee_consumption_m3"],
                "cleaning_consumption_m3": estimate_water["cleaning_consumption_m3"],
                "note": note_w.strip() or None,
            })
            ui.flash("success", f"Водопотребление за {period} рассчитано и сохранено.")
            st.rerun()
        except (ValueError, TypeError, KeyError) as exc:
            st.error(str(exc))

    if water_record:
        st.markdown("**Расчётная оценка**")
        w1, w2 = st.columns(2)
        w1.metric("Оценка потребления", f"{water_record['estimated_m3']:.2f} м³")
        w2.metric("Расчётная стоимость", f"{water_record['estimated_cost']:.2f}")
        components = pd.DataFrame([
            {"Составляющая": "Посетители", "Расчёт, м³": water_record["visitor_consumption_m3"]},
            {"Составляющая": "Сотрудники", "Расчёт, м³": water_record["employee_consumption_m3"]},
            {"Составляющая": "Уборка", "Расчёт, м³": water_record["cleaning_consumption_m3"]},
        ])
        st.dataframe(components, hide_index=True,
                     column_config={"Расчёт, м³": st.column_config.NumberColumn(format="%.2f")})
        st.markdown("**Фактическое потребление по счётчику**")
        if water_record["actual_m3"] is None:
            st.info("Показания счётчика не внесены; фактическое потребление неизвестно.")
        else:
            st.metric("Факт", f"{water_record['actual_m3']:.2f} м³")
            delta_w = water_record["actual_m3"] - water_record["estimated_m3"]
            st.metric("Факт − расчёт", f"{delta_w:+.2f} м³")
    else:
        st.info("Для выбранного месяца расчёт воды ещё не сохранён.")
