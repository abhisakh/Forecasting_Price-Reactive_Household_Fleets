"""The demo-day summary must not drift from the artefacts.

The summary goes out to the DSR Berlin demo day (Batch 48, 19 January 2027). It is
written in December, presented in January, and in between the artefacts may be
regenerated, a threshold re-pinned, or a study re-run. A number that was true
when the summary was written and is false when it is presented is the worst
possible outcome for a public demo.

So every number the summary quotes must be re-derived from the artefacts at test
time, and the summary's claims about what was measured must stay honest.

Run: python -m pytest tests/test_demo_day_summary.py -q
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
SUMMARY = ROOT / "docs" / "DEMO_DAY.md"


@pytest.fixture(scope="module")
def summary() -> str:
    return SUMMARY.read_text(encoding="utf-8")


# ------------------------------------------------------------------------------ the shape
def test_the_summary_exists_and_stays_near_300_words(summary):
    """A summary for a demo is short. If this drifts long, it is no longer the thing."""
    body = summary.split("\n\n")
    assert len(body) >= 5, "the summary lost a section"
    words = len(summary.split())
    assert 280 <= words <= 340, (
        f"the summary is {words} words; it should stay close to 300 so it is "
        f"readable on a slide and in the programme")


def test_it_has_a_title_and_a_problem_first(summary):
    """The title says what the project is; the first paragraph is the real-world driver."""
    first = summary.split("\n\n")[0]
    assert "\n" not in first.strip(), "the title must be the first block"
    assert len(first.split()) <= 20, "the title must be short enough for a programme"
    assert "MiSpeL" in summary.split("\n\n")[1], (
        "the first paragraph must be the rule change: the reason the project exists")


# ------------------------------------------------------------------------------ the numbers
def test_the_recovery_numbers_come_from_the_injection_artefact(summary):
    """19.0 / 20 and 11.1 EVs."""
    a = pd.read_csv(OUT / "study_20_weave_detector" / "injection_arms.csv")
    c = a[a["arm"].str.startswith("C")].iloc[0]
    d = a[a["arm"].str.startswith("D")].iloc[0]

    recovered = float(c["claim_cheapest_n"])
    assert f"{recovered:.1f}" in summary, f"the summary must quote {recovered:.1f}"
    recall = 100 * recovered / float(c["injected_price_aware"])
    assert f"{recall:.1f}%" in summary, f"the summary must quote {recall:.1f}%"

    evs = float(d["claim_ev_cheapest_fleet"])
    assert f"{evs:.1f}" in summary, f"the summary must quote {evs:.1f} EVs"


def test_the_false_alarm_rate_comes_from_the_sweep(summary):
    """3 false alarms in 600 control groups (0.50%), at the strict threshold."""
    g = pd.read_csv(OUT / "study_20_weave_detector" / "gate_metrics.csv")
    thr = float(g[g["quantile"] == 1.0].iloc[0]["threshold"])
    fa = pd.read_csv(OUT / "study_29_false_alarms" / "false_alarms.csv")
    n = len(fa)
    fires = int((fa["signal_price_following"] > thr).sum())
    assert str(fires) in summary, f"the summary must quote {fires} false alarms"
    assert f"{100 * fires / n:.2f}%" in summary, (
        f"the summary must quote the rate {100 * fires / n:.2f}%")
    assert "600" in summary, "the summary must give the denominator, not just the rate"


def test_the_german_saving_comes_from_the_balancing_group_study(summary):
    """1,257 MWh and 63,658 EUR at 400 devices."""
    s = pd.read_csv(OUT / "study_31_balancing_group" / "summary.csv")
    row = s[(s["devices"] == 400) & (s["arm"].str.startswith("fleet-aware"))].iloc[0]
    mwh = float(row["avoided_imbalance_mwh_per_year_vs_baseline"])
    eur = float(row["avoided_exposure_eur_per_year_vs_baseline"])
    assert f"{mwh:,.0f}" in summary, f"the summary must quote {mwh:,.0f} MWh"
    assert f"{eur:,.0f}" in summary, f"the summary must quote {eur:,.0f} EUR"


def test_the_mispel_volumes_come_from_the_artefact(summary):
    """1.44 one-way, 6.66 two-way."""
    m = pd.read_csv(OUT / "before_after_mispel.csv")
    one = m[m["regime"].str.startswith("before")].iloc[0]["grid_mwh_per_battery_year"]
    two = m[m["regime"].str.startswith("after")].iloc[0]["grid_mwh_per_battery_year"]
    assert f"{float(one):.2f}" in summary, f"the summary must quote {float(one):.2f}"
    assert f"{float(two):.2f}" in summary, f"the summary must quote {float(two):.2f}"


# ------------------------------------------------------------------------------ the honesty
def test_the_summary_does_not_claim_the_law_was_measured_here(summary):
    """The rule is an external fact. What this repo measures is the exposure."""
    low = summary.lower()
    for bad in ("we measure the mispel", "the repo measures the law",
                "our measurement of mispel", "we measured the mispel rule"):
        assert bad not in low, f"the summary claims {bad!r}"


def test_the_summary_keeps_the_scale_caveat(summary):
    """The fleet moves the price it settles against, so the advantage shrinks with scale.

    Dropping this sentence would turn a measured, bounded result into an
    unbounded one - the single easiest overclaim to make with this project.
    """
    assert "shrinks with scale" in summary, (
        "the summary must keep the scale caveat: the fleet-aware forecast's "
        "advantage shrinks as the fleet grows")
