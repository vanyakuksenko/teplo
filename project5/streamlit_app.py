"""Точка входа: две роли — отделение и менеджер."""

import streamlit as st

from db import init_db
from ui import show_flashes

st.set_page_config(
    page_title="Тепло ОПС",
    page_icon=":material/thermostat:",
    layout="wide",
)

init_db()

page = st.navigation(
    [
        st.Page(
            "app_pages/employee.py",
            title="Отделение",
            icon=":material/storefront:",
            help=(
                "Паспорт помещения и показания счётчика. Сотрудник вносит "
                "характеристики отделения и фактический расход за месяц."
            ),
        ),
        st.Page(
            "app_pages/manager.py",
            title="Менеджер",
            icon=":material/monitoring:",
            help=(
                "Паспорта всех отделений и сравнение фактического расхода "
                "с ожидаемым по модели. Список сортируется по отклонению."
            ),
        ),
    ],
    position="top",
)

st.title(page.title, icon=page.icon)
show_flashes()
page.run()
