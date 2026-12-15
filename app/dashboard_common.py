"""Thin Streamlit layer of the read-only dashboard (D-52, D-53, D-55): import path, cached
readers of the saved files (st.cache_data around the pure functions of src/app/dashboard_data.py)
and the frame of every page: the question as title with the disclaimer, the short answer, closed
"Details" expanders, the link to the next page, and attribution and sources at the bottom.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # `streamlit run app/Summary.py` puts only app/ on the path
    sys.path.insert(0, str(ROOT))

import pandas as pd
import streamlit as st

from src.app import dashboard_data as dd


@st.cache_data(show_spinner=False)
def report(path: str) -> pd.DataFrame:
    """A saved CSV under reports/, by its path relative to the repository root."""
    return dd.read_report(Path(path))


@st.cache_data(show_spinner=False)
def hourly(case: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    return dd.read_case(case)


@st.cache_data(show_spinner=False)
def worked_example() -> pd.DataFrame:
    return dd.read_worked_example()


@st.cache_data(show_spinner=False)
def frozen_windows() -> pd.DataFrame:
    return dd.frozen_windows()


@st.cache_data(show_spinner=False)
def tau_by_hour() -> pd.DataFrame:
    return dd.tau_by_hour()


@st.cache_data(show_spinner=False)
def fixed_tau_curve(case: str) -> pd.DataFrame:
    fan, dec = hourly(case)
    return dd.fixed_tau_curve(fan, dec, dd.WHATIF_KIND[case])


@st.cache_data(show_spinner=False)
def manifest_sources() -> pd.DataFrame:
    return dd.manifest_sources()


@st.cache_data(show_spinner=False)
def git_commit() -> str | None:
    return dd.git_commit()


# Number formats of the tables (D-54): thousands separator; MWh 1 decimal; TL 0 decimals (2 in
# the hourly tables); prices and unit costs in TL/MWh 2 decimals; tau 3 decimals; shares in %.
def mwh(label: str | None = None, help: str | None = None):
    return st.column_config.NumberColumn(label, format="%,.1f", help=help)


def tl(label: str | None = None, help: str | None = None, decimals: int = 0):
    return st.column_config.NumberColumn(label, format=f"%,.{decimals}f", help=help)


def price(label: str | None = None, help: str | None = None):
    return st.column_config.NumberColumn(label, format="%,.2f", help=help)


def tau(label: str | None = None, help: str | None = None):
    return st.column_config.NumberColumn(label, format="%.3f", help=help)


def share(label: str | None = None, help: str | None = None):
    return st.column_config.NumberColumn(label, format="percent", help=help)


def reduction(label: str | None = None, help: str | None = None):
    """Cost reductions with exactly 2 decimals, as in Progress Report 2 (the step sets the
    precision of the percent format)."""
    return st.column_config.NumberColumn(label, format="percent", step=0.0001, help=help)


def count(label: str | None = None, help: str | None = None):
    return st.column_config.NumberColumn(label, format="%,d", help=help)


def chart(title: str, figure, alt: str) -> None:
    """A chart with its title written above it, so the title is never cut (D-54)."""
    st.markdown(f"**{title}**")
    st.altair_chart(figure, alt=alt)


def header(title: str, page_title: str) -> None:
    st.set_page_config(page_title=page_title, page_icon=":material/wind_power:", layout="wide")
    st.title(title)
    st.info(dd.DISCLAIMER, icon=":material/info:")


ANSWER_PREFIX = "**Short answer.** "


def answer(text: str) -> None:
    """The one-sentence answer under the question; `text` is built from saved files."""
    st.markdown(ANSWER_PREFIX + text)


DETAILS_PREFIX = "Details: "


def details(topic: str, icon: str = ":material/expand_content:"):
    """A closed expander for everything below the main chart (D-55)."""
    return st.expander(DETAILS_PREFIX + topic, expanded=False, icon=icon)


# story order of the pages (D-55)
STORY = (("Summary.py", "Did the τ̂ bid reduce imbalance cost?"),
         ("pages/1_One_hour_step_by_step.py", "How does the bidding rule decide in one hour?"),
         ("pages/2_Reliability.py", "Can the forecast probabilities be trusted?"),
         ("pages/3_Cost_saving.py", "Where does the saving come from?"))


def next_page(current: str) -> None:
    names = [p for p, _ in STORY]
    i = names.index(current)
    if i + 1 < len(STORY):
        page, question = STORY[i + 1]
        st.page_link(page, label=f"Next: {question}", icon=":material/arrow_forward:")


def footer() -> None:
    st.divider()
    st.caption(dd.OPEN_METEO)
    st.caption("Generation, price and imbalance price data: EPIAS Transparency Platform.")
    commit = git_commit()
    st.caption(f"Code version (git commit): `{commit}`" if commit else
               "Code version (git commit): not available")
    with st.expander("Hourly data sources (reports/dashboard/manifest.csv)",
                     icon=":material/description:"):
        st.dataframe(manifest_sources(), hide_index=True,
                     alt="Source files and SHA-256 prefixes of the exported hourly files")
