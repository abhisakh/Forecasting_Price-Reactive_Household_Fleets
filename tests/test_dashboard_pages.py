"""Every dashboard page must render, with content, and without an exception.

The dashboard is ten pages, each with its own data file and its own code.
A page that raises is obvious; a page that renders EMPTY is not: a missing
data file makes the loader return None and the page shows a caption saying
which file to build, instead of the chart. Both are failures.

This runs each page function through Streamlit's own script runner and
counts what it produced.

It needs streamlit and plotly. Without them the test skips rather than
fails: the dashboard is an optional leg of the repo.

Run: python -m pytest tests -q
"""
from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

pytest.importorskip("streamlit.testing.v1", reason="the dashboard needs streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

PAGES = [
    ("overview", "Overview"),
    ("market", "Market context"),
    ("synthetic", "A & B: synthetic homes"),
    ("realcheck", "Real-data check"),
    ("study_c", "C: real feeders"),
    ("study_d", "D: foreign herd"),
    ("study_e", "E: improvements"),
    ("study_f", "F: euros at real reBAP"),
    ("plausibility", "Are the herd sizes plausible?"),
    ("methods", "Methods & limitations"),
]

WRAPPER = """import sys
sys.path.insert(0, {dashboard!r})
import pages_content as pc
pc.{func}()
"""


@pytest.mark.parametrize("func,title", PAGES, ids=[p[0] for p in PAGES])
def test_the_page_renders(func, title):
    """The page must render with content and no exception."""
    with tempfile.TemporaryDirectory() as tmp:
        wrapper = Path(tmp) / "page.py"
        wrapper.write_text(WRAPPER.format(dashboard=str(ROOT / "dashboard"), func=func))
        at = AppTest.from_file(str(wrapper), default_timeout=180)
        at.run()

        assert not at.exception, (
            f"the {title} page raised: "
            + "".join(str(e.value) for e in at.exception)[:500])

        produced = (len(at.markdown) + len(at.caption) + len(at.dataframe)
                    + len(at.get("plotly_chart")))
        assert produced > 0, (
            f"the {title} page rendered nothing. A missing data file makes the "
            f"loader return None and the page shows a caption instead of the "
            f"chart -- build it with scripts/build_dashboard_data.py.")


def test_the_dashboard_covers_every_page_in_the_navigation():
    """A page added to the navigation must be covered by this test."""
    app = (ROOT / "dashboard" / "app.py").read_text()
    in_nav = set(re.findall(r"pc\.(\w+)", app))
    in_nav.discard("PAGES")      # pc.PAGES is the link registry, not a page
    covered = {p[0] for p in PAGES}
    missing = in_nav - covered
    assert not missing, (
        f"these pages are in the navigation but not in the page test: "
        f"{sorted(missing)}. Add them to tests/test_dashboard_pages.py.")
