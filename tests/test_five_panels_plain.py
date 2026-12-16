"""The five-panel page must read as plain English for an external audience.

The numbers are already pinned by test_five_panels.py; this file pins the WORDS.
A reader outside the project must be able to follow the page without knowing the
project's internal vocabulary, so:

  - the three populations are NAMED and DEFINED, not called "portfolios";
  - the two datasets are NAMED on the page;
  - the internal jargon does not appear in the RENDERED text.

The last one is checked on the RENDERED page, not on the source: a term can be
absent from the source and present in a chart's legend, a table header or a
tooltip, and those are exactly what a reader sees.

Run: python -m pytest tests/test_five_panels_plain.py -q
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import re
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "dashboard"))

DASH = ROOT / "dashboard" / "pages_content.py"

pytest.importorskip("streamlit.testing.v1", reason="the dashboard needs streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

WRAPPER = """import sys
sys.path.insert(0, {dashboard!r})
import pages_content as pc
pc.{func}()
"""


def _render(func: str) -> str:
    """The panel's rendered text: the KPI tiles, the notes and the takeaways."""
    with tempfile.TemporaryDirectory() as tmp:
        wrapper = Path(tmp) / "page.py"
        wrapper.write_text(WRAPPER.format(dashboard=str(ROOT / "dashboard"), func=func))
        at = AppTest.from_file(str(wrapper), default_timeout=600)
        at.run()
        assert not at.exception, (
            f"the {func} panel raised: "
            + "".join(str(e.value) for e in at.exception)[:500])
        return "\n".join(m.value for m in at.markdown)


@pytest.fixture(scope="module")
def p1() -> str:
    return _render("panel_detection")


@pytest.fixture(scope="module")
def dash() -> str:
    return DASH.read_text(encoding="utf-8")


def _plain(text: str) -> str:
    """The rendered text without the HTML, for a wording check."""
    return re.sub(r"<[^>]+>", " ", text)


# ------------------------------------------------------------------------------ the naming
def test_the_three_populations_are_named(p1):
    """The reader must be able to tell the three groups apart by name."""
    for name in ("UK Target Groups Flagged (Price-Chasing)",
                 "False Alarms on Control Groups",
                 "Real UK Night-Charging Feeders Found",
                 "Dataset & Coverage"):
        assert name in p1, f"the panel must carry the tile {name!r}"


def test_the_populations_are_defined_not_just_named(p1):
    """A name is not a definition: the panel must say what each group IS.

    The check is on the DEFINING words, not on the population's name: the name
    appears in the KPI tile whatever happens, so a check for the name alone would
    pass on a panel that says nothing about what the group is.
    """
    text = _plain(p1).lower()
    # a target group is a feeder group SCANNED for price-chasing
    assert "scanned for chargers that chase the price" in text, (
        "the panel must say what a target group is")
    # a clean control group is ordinary homes with no fleet
    assert "ordinary uk homes with no ev or battery fleet" in text, (
        "the panel must say what a control group is")
    # a known night-charging feeder is a real feeder with heavy overnight charging
    assert "heavy overnight charging" in text, (
        "the panel must say what a known night-charging feeder is")
    # and the coverage tile names all three populations and the German side
    assert "uk target groups" in text, "the coverage tile must name the UK groups"
    assert "clean control groups" in text, "the coverage tile must name the controls"
    assert "german feeders" in text, "the coverage tile must name the German feeders"


def test_the_datasets_are_named_on_the_page(dash):
    """Each panel must name the dataset it uses.

    Checked PER PANEL, not across the whole file: a file-level search is
    satisfied by one panel naming the dataset while the panel that needs it does
    not, which is exactly the drift the check is meant to catch.
    """
    src = dash

    def panel_body(func: str) -> str:
        start = src.index(f"def {func}(")
        nxt = src.find("\ndef ", start + 1)
        return src[start:nxt if nxt > 0 else len(src)]

    for func in ("panel_detection", "panel_recovery"):
        body = panel_body(func)
        assert "UK Smart-Meter Data (Weave" in body, (
            f"{func} must name the UK dataset it uses")
    for func in ("panel_rebap", "panel_scale", "panel_value"):
        body = panel_body(func)
        assert "German Grid & Balancing Data" in body, (
            f"{func} must name the German dataset it uses")
    # and the provenance panel must carry both. The call is extracted by matching
    # its parentheses, not by cutting at the first ")": the panel's own text
    # contains parentheses, and a naive cut truncates the panel it is checking.
    start = src.index("provenance(", src.index("def five_panels("))
    depth = 0
    for i in range(start + len("provenance(") - 1, len(src)):
        if src[i] == "(":
            depth += 1
        elif src[i] == ")":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    else:
        raise AssertionError("the provenance call was not closed")
    prov = src[start:end]
    prov = " ".join(part.strip().strip('"') for part in prov.split("\n"))
    assert "Weave" in prov, "the provenance panel must name the UK dataset"
    assert "FeederBW" in prov, "the provenance panel must name the German dataset"


def test_the_threshold_is_called_the_strict_detection_threshold(p1):
    plain = _plain(p1)
    assert "Strict Detection Threshold" in plain, (
        "the threshold must be named in plain English")
    assert "kW/home" in plain or "kW per home" in plain, (
        "the threshold must carry its unit")


# ------------------------------------------------------------------------------ the jargon
def test_the_internal_jargon_is_not_in_the_rendered_panel_1(p1):
    """The terms an outside reader cannot decode must not appear.

    Checked on the RENDERED text, so a chart legend or a table header counts.
    """
    plain = _plain(p1).lower()
    for term in ("portfolio", "the gate", "treatment arm", "288-slot"):
        assert term not in plain, (
            f"the panel still says {term!r}, which an outside reader cannot decode")


def test_the_internal_jargon_is_not_in_the_rendered_page():
    """The whole page, not just panel 1."""
    with tempfile.TemporaryDirectory() as tmp:
        wrapper = Path(tmp) / "page.py"
        wrapper.write_text(WRAPPER.format(dashboard=str(ROOT / "dashboard"),
                                          func="five_panels"))
        at = AppTest.from_file(str(wrapper), default_timeout=600)
        at.run()
        assert not at.exception, (
            "".join(str(e.value) for e in at.exception)[:500])
        parts = [m.value for m in at.markdown]
        for ch in at.get("plotly_chart"):
            parts.append(str(ch.value))
        plain = _plain("\n".join(parts)).lower()
    for term in ("portfolio", "the gate", "treatment arm", "288-slot", "price-blind"):
        assert term not in plain, (
            f"the page still says {term!r}, which an outside reader cannot decode")


def test_panel_1_says_what_data_is_plotted(p1):
    """The reader must be told which data the panel rests on."""
    plain = _plain(p1)
    assert "Weave" in plain, "the panel must name the UK dataset"
    assert "half-hourly" in plain or "15-minute" in plain, (
        "the panel must say the data's time resolution")


def test_panel_1_has_three_explanation_points(p1):
    """A dense paragraph is a table nobody reads: the box is three short points."""
    m = re.search(r'<div class="takeaway"><ul>(.*?)</ul></div>', p1, flags=re.S)
    assert m, "the panel's explanation must be a bulleted box"
    assert m.group(1).count("<li>") == 3, (
        f"the explanation has {m.group(1).count('<li>')} points; it must be 3")
    for lead in ("What data is plotted", "What the model detects", "Why Germany matters next"):
        assert lead in m.group(1), f"the explanation must lead with {lead!r}"
