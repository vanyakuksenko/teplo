"""Страница сотрудника отделения: паспорт помещения и показания счётчика."""

from __future__ import annotations

import streamlit as st

import db
import schema
import ui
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
    st.info("По этому отделению пока нет показаний.")
    st.stop()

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

st.markdown("**Последние показания**")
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
