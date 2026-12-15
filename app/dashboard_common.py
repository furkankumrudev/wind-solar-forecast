"""Thin Streamlit layer of the read-only dashboard (D-52, D-53): import path, cached readers of
the saved files (st.cache_data around the pure functions of src/app/dashboard_data.py) and the
frame of every page (disclaimer at the top, attribution and sources at the bottom).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # `streamlit run app/streamlit_app.py` puts only app/ on the path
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


def header(title: str, page_title: str) -> None:
    st.set_page_config(page_title=page_title, page_icon=":material/wind_power:", layout="wide")
    st.title(title)
    st.info(dd.DISCLAIMER, icon=":material/info:")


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
