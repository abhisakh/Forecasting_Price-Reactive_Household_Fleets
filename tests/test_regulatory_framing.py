"""The regulatory framing must stay true, and its numbers must stay sourced.

The project's reason for existing is a law change and two 2026 papers. That framing
is prose, so it can drift like any other prose - and a demo built on a mis-stated
regulation is worse than one with no regulation in it. So:

  - the numbers the framing quotes from THIS repo must come from the artefacts;
  - the external figures (the law, the papers) must be attributed, with their
    source named, so a reader can check them - and must not be presented as the
    repo's own measurements.

Run: python -m pytest tests/test_regulatory_framing.py -q
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"


@pytest.fixture(scope="module")
def readme() -> str:
    return (ROOT / "README.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def findings() -> str:
    return (OUT / "first_estimate_findings.md").read_text(encoding="utf-8")


# ------------------------------------------------------------------------------ the law
def test_both_documents_name_the_law_and_its_date(readme, findings):
    """The change is what the project is for; both documents must name it."""
    for text, name in ((readme, "README"), (findings, "findings")):
        assert "MiSpeL" in text, f"the {name} must name the rule change"
        assert "1 October 2026" in text or "1. Oktober 2026" in text, (
            f"the {name} must give the rule's date")
        assert "618-25-02" in text, (
            f"the {name} must give the decision's file reference, so a reader can "
            f"look it up")


def test_the_rule_is_described_by_what_it_does_not_by_what_it_is_called(readme):
    """A reader must learn the CONSEQUENCE, not just the acronym."""
    assert "bidirectional" in readme.lower(), (
        "the README must say the devices now trade in both directions")
    assert "EEG" in readme, "the README must say what the rule changes for the support"


# ------------------------------------------------------------------------------ the papers
def test_both_papers_are_cited_with_their_author_and_date(readme, findings):
    """The two papers are the external evidence; both must be named."""
    for text, name in ((readme, "README"), (findings, "findings")):
        assert "Fraunhofer" in text, f"the {name} must cite the Fraunhofer ISE paper"
        assert "Gandhi" in text, f"the {name} must name its author"
        assert "Hirth" in text, f"the {name} must cite Hirth's paper"
        assert "2609.35111" in text, (
            f"the {name} must give Hirth's paper an identifier a reader can find")


def test_hirths_central_numbers_are_attributed_not_asserted(readme, findings):
    """The 83 % and the 6 % are Hirth's findings, not this repo's.

    If they are quoted, the reader must be able to see they came from the paper:
    the number and the attribution have to travel together.
    """
    for text, name in ((readme, "README"), (findings, "findings")):
        assert "83" in text and "6" in text, (
            f"the {name} should carry Hirth's two figures")
        # the attribution must be in the same paragraph as the number
        i = text.index("83")
        assert "Hirth" in text[max(0, i - 1200):i + 1200], (
            f"the {name} quotes Hirth's 83 % without attributing it")


# ------------------------------------------------------------------------------ the numbers
def test_the_before_after_mispel_numbers_come_from_the_artifact(readme, findings):
    """6.66 and 1.44 MWh/yr are the repo's own measurement."""
    df = pd.read_csv(OUT / "before_after_mispel.csv")
    one = df[(df.regime.str.startswith("before")) & (df.national_batteries == 0)]
    two = df[(df.regime.str.startswith("after")) & (df.national_batteries == 0)]
    assert len(one) == 1 and len(two) == 1, "the artefact's shape changed"
    v_one = float(one["grid_mwh_per_battery_year"].iloc[0])
    v_two = float(two["grid_mwh_per_battery_year"].iloc[0])
    for text, name in ((readme, "README"), (findings, "findings")):
        assert f"{v_one:.2f}" in text, f"the {name} must quote {v_one:.2f}"
        assert f"{v_two:.2f}" in text, f"the {name} must quote {v_two:.2f}"


def test_the_herding_feedback_claim_comes_from_the_artifact(readme, findings):
    """The 'blind is cheaper at 10k' claim must be the artefact's."""
    df = pd.read_csv(OUT / "herding_feedback.csv")
    row = df[(df.national_devices == 10_000) & (df.unanticipated_share == 1.0)].iloc[0]
    blind = float(row["eur_per_device_year_blind"])
    average = float(row["eur_per_device_year_average"])
    assert blind < average, (
        "the artefact no longer says the blind forecast is cheaper at 10k; the "
        "documentation must be reworded")
    for text, name in ((readme, "README"), (findings, "findings")):
        assert "10k" in text, f"the {name} must name the fleet size"
        assert "cheaper" in text, f"the {name} must say which forecast is cheaper"


def test_the_framing_does_not_claim_the_law_is_measured_here(readme):
    """The regulation is an EXTERNAL fact; the repo measures the exposure, not the law.

    A sentence that says the repo shows the law's effect would be a claim it
    cannot support, and the guard is here to catch exactly that.
    """
    bad = ("we measure the MiSpeL effect", "the repo measures the law",
           "our measurement of MiSpeL", "we measured the MiSpeL rule",
           "we show the effect of MiSpeL", "our measurement of the law")
    low = readme.lower()
    for b in bad:
        assert b.lower() not in low, (
            f"the README claims {b!r}: the rule is an external fact, and what this "
            f"repo measures is the exposure and the detection")
