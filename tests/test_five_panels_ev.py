"""Panel 1's third family: the fixed-window EV claim and its physical gate.

The panel now carries TWO claims with TWO different mechanisms:

  - the price-following claim, gated by a SIGNAL THRESHOLD read from the artefact;
  - the fixed-window EV claim, gated on the METERS by a physical energy bound.

They must not be mixed. Each has its own denominator (40 real night chargers, 600
ordinary portfolios, 65 real portfolios), and the page must quote each from its
own artefact.

These checks are on the RENDERED page, so they fail when the page says something
different from what the artefacts hold.

Run: python -m pytest tests/test_five_panels_ev.py -q
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import re
import sys
import tempfile
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "dashboard"))

DASH = ROOT / "dashboard" / "pages_content.py"
OUT = ROOT / "outputs"

pytest.importorskip("streamlit.testing.v1", reason="the dashboard needs streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

WRAPPER = """import sys
sys.path.insert(0, {dashboard!r})
import pages_content as pc
pc.{func}()
"""


def _render(func: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        wrapper = Path(tmp) / "page.py"
        wrapper.write_text(WRAPPER.format(dashboard=str(ROOT / "dashboard"), func=func))
        at = AppTest.from_file(str(wrapper), default_timeout=300)
        at.run()
        assert not at.exception, (
            f"the {func} panel raised: "
            + "".join(str(e.value) for e in at.exception)[:500])
        return "\n".join(m.value for m in at.markdown)


@pytest.fixture(scope="module")
def rendered() -> str:
    return _render("panel_detection")


@pytest.fixture(scope="module")
def dash() -> str:
    return DASH.read_text(encoding="utf-8")


def _panel_body(src: str, func: str) -> str:
    start = src.index(f"def {func}(")
    nxt = src.find("\ndef ", start + 1)
    return src[start:nxt if nxt > 0 else len(src)]


# ------------------------------------------------------------------------------ the counts
def test_panel_1_quotes_the_ev_detection_count_from_the_artifact(rendered):
    """The number of real night chargers found is READ, not typed."""
    tail = pd.read_csv(OUT / "study_29_flat_rate_family/real_tail.csv")
    fires = int(tail["ev_flat_rate_fires"].sum())
    assert f"{fires} of {len(tail)}" in rendered, (
        f"{fires} of {len(tail)} real night chargers fire the gated EV family; "
        f"the page must say that")


def test_panel_1_quotes_the_ev_false_alarm_rate_from_the_artifact(rendered):
    """The EV family's false-alarm rate has its OWN denominator: the 600 portfolios."""
    fa = pd.read_csv(OUT / "study_29_false_alarms/false_alarms.csv")
    fires = int(fa["ev_flat_rate_fires"].sum())
    assert f"{fires} of {len(fa)}" in rendered, (
        f"{fires} of {len(fa)} ordinary portfolios fire the gated EV family; the "
        f"page must say that")
    assert f"{fires / len(fa):.2%}" in rendered, (
        f"the EV false-alarm rate is {fires / len(fa):.2%}; the page must state it")


def test_panel_1_keeps_the_two_families_denominators_apart(rendered):
    """The price-following claim and the EV claim must not share a denominator."""
    fa = pd.read_csv(OUT / "study_29_false_alarms/false_alarms.csv")
    claims = pd.read_csv(OUT / "study_20_weave_detector/portfolio_claims.csv")
    # the price-following false-alarm count and the EV one are DIFFERENT numbers
    # unless they happen to coincide; if they coincide the denominators are still
    # different populations, so the page must mention both populations.
    assert f"{len(claims)}" in rendered, "the page must state the 65 real portfolios"
    assert f"{len(fa)}" in rendered, "the page must state the 600 ordinary portfolios"


def test_panel_1_quotes_feeder_45_from_the_artifact(rendered):
    """The German specificity check is READ from the FeederBW artefact."""
    pr = pd.read_csv(OUT / "feederbw/price_response_per_feeder.csv")
    r = pr[pr["feeder"].astype(str) == "45"].iloc[0]
    assert f"{float(r['b_dp_night']) * 1000:.1f}" in rendered, (
        f"Feeder 45's night price response is "
        f"{float(r['b_dp_night']) * 1000:.1f} W/home; the page must show it")
    assert f"{float(r['b_dp_night']) / float(r['se_dp_night']):.2f}" in rendered, (
        f"the t-statistic is "
        f"{float(r['b_dp_night']) / float(r['se_dp_night']):.2f}; the page must show it")


# ------------------------------------------------------------------------------ the mechanism
def test_panel_1_says_the_ev_family_is_gated_on_the_meters_not_a_threshold(dash):
    """The EV family's gate is PHYSICAL. A page that calls it a threshold is wrong."""
    body = _panel_body(dash, "panel_detection")
    assert "night energy" in body or "night-time price response" in body, (
        "the page must explain that the EV family is gated on the energy the "
        "meters show")


def test_panel_1_does_not_type_the_ev_counts(dash):
    """The counts come from the artefacts; a typed literal is a second source."""
    body = _panel_body(dash, "panel_detection")
    # the number of real night chargers must come from the artefact's length
    assert "len(real_tail)" in body, "the tail's size must be read from the artefact"
    assert "len(false_alarms)" in body
    # and there must be no literal count of the EV family anywhere in the panel
    for m in re.finditer(r"\b(\d+)\s+of\s+\d+", body):
        raise AssertionError(
            f"the panel types a count ({m.group(0)}); it must be read from the artefact")


def test_the_ev_gate_is_not_applied_to_the_price_following_families():
    """The gate belongs to the EV family alone."""
    src = (ROOT / "src" / "fleetcast" / "evgate.py").read_text(encoding="utf-8")
    assert "cheapest_n" not in src
    imp = (ROOT / "src" / "fleetcast" / "improvements.py").read_text(encoding="utf-8")
    assert "ev_flat_rate_gate" not in imp, (
        "the price-following path must not call the EV gate")


# ------------------------------------------------------------------------------ the typo
def test_panel_1_has_no_stray_ellipsis(dash):
    """A '...' inside a caption parenthesis is a typo, not a placeholder."""
    body = _panel_body(dash, "panel_detection")
    for m in re.finditer(r"\([^)]*\)", body):
        inner = m.group(0)
        if "..." in inner:
            raise AssertionError(
                f"a stray ellipsis inside a caption parenthesis: {inner!r}")


def test_the_page_has_no_stray_ellipsis_anywhere():
    """The whole page, not just panel 1."""
    src = DASH.read_text(encoding="utf-8")
    start = src.index("def five_panels(")
    nxt = src.find("\ndef ", start + 1)
    body = src[start:nxt if nxt > 0 else len(src)]
    for m in re.finditer(r"\([^)]*\)", body):
        if "..." in m.group(0):
            raise AssertionError(
                f"a stray ellipsis inside a caption parenthesis: {m.group(0)!r}")
