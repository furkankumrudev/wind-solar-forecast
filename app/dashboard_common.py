"""Thin Streamlit layer of the read-only dashboard (D-52, D-53, D-55, D-60): import path, cached
readers of the saved files (st.cache_data around the pure functions of src/app/dashboard_data.py)
and the parts every page shares: the question as title with the disclaimer, the short answer, the
wind/solar choice, result cards, charts, tables, closed "Details" sections, the link to the next
page and the sources at the bottom.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # `streamlit run app/Summary.py` puts only app/ on the path
    sys.path.insert(0, str(ROOT))

import pandas as pd
import streamlit as st

from src.app import dashboard_charts as charts
from src.app import dashboard_data as dd
from src.app import dashboard_story as story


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
# the hourly tables); prices and unit costs in TL/MWh 2 decimals; tau 3 decimals; shares in %
# with 1 decimal, cost reductions with 2 as in Progress Report 2. Percent columns hold
# fractions; `table` turns them into percent. The percent format of Streamlit is not used: it
# follows the language of the browser ("%7,53" in Turkish) and cuts decimals instead of rounding
# them (7.528% was shown as 7.52%, D-60).
PERCENT = "%%"


def number(label: str, spec: str, help: str | None = None):
    return st.column_config.NumberColumn(label, format=spec, help=help)


def mwh(label: str, help: str | None = None):
    return number(label, "%,.1f", help)


def tl(label: str, help: str | None = None, decimals: int = 0):
    return number(label, f"%,.{decimals}f", help)


def price(label: str, help: str | None = None):
    return number(label, "%,.2f", help)


def tau(label: str, help: str | None = None):
    return number(label, "%.3f", help)


def share(label: str, help: str | None = None, decimals: int = 1):
    return number(label, f"%.{decimals}f{PERCENT}", help)


def reduction(label: str, help: str | None = None):
    return share(label, help, decimals=2)


def count(label: str, help: str | None = None):
    return number(label, "%,d", help)


# columns of the tables of comparisons
INTERVAL_COLUMNS = {"reduction": reduction("Cost reduction"),
                    "reduction_ci_low_1d": reduction("95% low (1-day)"),
                    "reduction_ci_high_1d": reduction("95% high (1-day)"),
                    "reduction_ci_low_7d": reduction("95% low (7-day)"),
                    "reduction_ci_high_7d": reduction("95% high (7-day)")}
READING_COLUMNS = {"category_1d": "Reading (1-day blocks)",
                   "category_7d": "Reading (7-day blocks)", "fragile": "Fragile"}


def table(data: pd.DataFrame, columns: dict, alt: str) -> None:
    """The columns of `data` named in `columns`, in that order. `columns`: column -> its plain
    name, or one of the number formats above with the plain name."""
    percent = [name for name, config in columns.items() if isinstance(config, dict)
               and str(config["type_config"].get("format")).endswith(PERCENT)]
    st.dataframe(data[list(columns)].assign(**{name: 100 * data[name] for name in percent}),
                 hide_index=True, column_config=columns, alt=alt)


def header(title: str, page_title: str) -> None:
    st.set_page_config(page_title=page_title, page_icon=":material/wind_power:", layout="wide")
    st.title(title)
    st.info(dd.DISCLAIMER, icon=":material/info:")


ANSWER_PREFIX = "**Short answer.** "


def answer(text: str) -> None:
    """The one-sentence answer under the question; `text` is built from saved files."""
    st.markdown(ANSWER_PREFIX + text)


CASE_KEY = "case"


def pick_case() -> str:
    """Wind or solar; the choice is kept when the reader moves to another page. Every page has
    its own widget with this key, and a new widget does not take over the value of the old one,
    so the choice is set again in each run."""
    st.session_state[CASE_KEY] = st.session_state.get(CASE_KEY) or "wind"
    return st.segmented_control("Case", options=list(dd.CASES), key=CASE_KEY, required=True,
                                format_func=story.CASE_NAME.get, persist_state="session")


READING_HELP = ("Reading rule of the test plan, from the 95% interval with 1-day blocks. "
                "Supported: the whole interval is on the lower-cost side. Contradicted: it is on "
                "the higher-cost side. No clear difference: it contains zero.")


def result_cards(cards: Sequence[story.Card]) -> None:
    """Cards side by side, each read from top to bottom: '<title>: imbalance cost 7.53% lower
    than ...', the interval and the reading."""
    for column, c in zip(st.columns(len(cards)), cards, strict=True):
        with column, st.container(border=True, height="stretch"):
            st.markdown(f"**{c.title}**", help=f"Technical name: {c.technical}")
            st.metric("Imbalance cost", c.value)
            st.caption(f"{c.than}  \n{c.note}")
            with st.container(horizontal=True, gap="small"):
                st.badge(c.reading, color=c.color, help=READING_HELP)
                if c.fragile:
                    st.badge("fragile: 7-day blocks read differently", color="orange",
                             icon=":material/warning:")


def chart(title: str, figure, alt: str, height: int | None = None, columns: int = 2) -> None:
    """A chart with its title written above it, so the title is never cut (D-54), and its
    legend in at most `columns` columns above the plot. `height`: of the plot, in px."""
    st.markdown(f"**{title}**")
    st.altair_chart(charts.for_page(figure, height, columns), alt=alt)


DETAILS_PREFIX = "Details: "


def details(topic: str, body: Callable[[], None], icon: str) -> None:
    """A closed section for everything below the main chart (D-55). `body` runs only while the
    section is open, so a page neither computes nor sends what is not shown (D-60)."""
    section = st.expander(DETAILS_PREFIX + topic, icon=icon, key=f"open_{body.__name__}",
                          on_change="rerun")
    if section.open:
        with section:
            body()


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
    commit = git_commit()
    version = f"`{commit}`" if commit else "not available"
    st.caption(f"{dd.OPEN_METEO} Generation, price and imbalance price data: EPIAS Transparency "
               f"Platform. Code version (git commit): {version}")
