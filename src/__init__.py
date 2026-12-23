"""Project code. Run the steps from the repository root, e.g. `python -m src.data.build_master`.

The downloaded data (data/) are not in the repository. A step that does not find one of these
files stops with a short message instead of a traceback.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import TracebackType

DATA_DIR = "data"
MISSING_DATA = """
Not found: {path}

This step reads the downloaded data (data/), which are not in the repository.
README.md, section "Data", says how to get them.
The dashboard, the project site and the tests run without the data."""


def explain_missing_data(kind: type[BaseException], error: BaseException,
                         trace: TracebackType | None) -> None:
    """`sys.excepthook`: the message above for a missing file under data/, else the traceback."""
    path = getattr(error, "filename", None)
    if isinstance(error, FileNotFoundError) and Path(str(path)).parts[:1] == (DATA_DIR,):
        print(MISSING_DATA.format(path=Path(path).absolute()), file=sys.stderr)
    else:
        sys.__excepthook__(kind, error, trace)


sys.excepthook = explain_missing_data
