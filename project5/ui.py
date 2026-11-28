"""Небольшие общие помощники интерфейса."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import schema


def recent_periods(count: int = 24) -> list[str]:
    periods = pd.period_range(
        end=pd.Timestamp.today().normalize(), periods=count, freq="M"
    )
    return [str(period) for period in periods][::-1]


def flash(kind: str, message: str) -> None:
    if "_flash" not in st.session_state:
        st.session_state["_flash"] = []
    st.session_state["_flash"].append((kind, message))


def show_flashes() -> None:
    messages = st.session_state.get("_flash", [])
    if messages:
        st.session_state["_flash"] = []
    for kind, message in messages:
        getattr(st, kind)(message)


def category_select(
    label: str,
    column: str,
    current,
    key: str,
    help_text: str | None = None,
    container=None,
):
    options = schema.CATEGORY_OPTIONS[column]
    values = [value for _, value in options]
    labels = {value: text for text, value in options}
    if current not in values:
        current = values[0]
    target = container if container is not None else st
    return target.selectbox(
        label,
        values,
        index=values.index(current),
        format_func=lambda value: labels.get(value, str(value)),
        key=key,
        help=help_text,
    )


def fmt_number(value: float, digits: int = 1) -> str:
    if value is None or pd.isna(value):
        return "—"
    text = f"{value:,.{digits}f}"
    return text.replace(",", " ").replace(".", ",")


def delta_css(value: float) -> str:
    if pd.isna(value):
        return ""
    if value > 0:
        return "color: #b42318; font-weight: 600"
    if value < 0:
        return "color: #067647; font-weight: 600"
    return ""
