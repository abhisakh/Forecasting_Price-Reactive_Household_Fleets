"""The dashboard's loader must not cache a missing file, nor a stale one.

Both defects have the same shape: the dashboard server starts once and stays up
for days, while the study outputs are written and re-written underneath it. A
cache keyed only on the file path then serves a value that no longer describes
the disk:

  - a MISSING file was read as None and that None was cached, so the page kept
    saying "artefacts are missing" for ever after the file appeared;
  - a file that was RE-RUN kept its old contents in the cache, so the page
    showed numbers that were no longer in the artefact behind them.

Both are the same failure the repo cares about elsewhere: a renderer that
disagrees with the artefact it reads.

Run: python -m pytest tests -q
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
import tempfile
import time
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

pytest.importorskip("streamlit.testing.v1", reason="the dashboard needs streamlit")

import data as D  # noqa: E402


def test_a_file_that_appears_after_the_first_read_is_picked_up():
    """The bug this fixes: read a missing file, create it, read it again."""
    with tempfile.TemporaryDirectory() as tmp:
        rel = f"_loader_probe_{int(time.time() * 1000)}.csv"
        target = D.OUT / rel
        try:
            assert D.csv(rel) is None, "the probe file does not exist yet"

            # now the study "produces" it, exactly as a re-run would
            pd.DataFrame({"a": [1, 2, 3]}).to_csv(target, index=False)

            got = D.csv(rel)
            assert got is not None, (
                "the loader cached the missing-file None: the file exists now and "
                "must be read")
            assert len(got) == 3
        finally:
            if target.exists():
                target.unlink()


def test_a_file_that_is_re_written_is_read_again():
    """The other bug: re-run a study, and the dashboard must show the new numbers."""
    with tempfile.TemporaryDirectory() as tmp:
        rel = f"_loader_probe2_{int(time.time() * 1000)}.csv"
        target = D.OUT / rel
        try:
            pd.DataFrame({"a": [1, 2, 3]}).to_csv(target, index=False)
            first = D.csv(rel)
            assert first is not None and len(first) == 3

            # the study is re-run and writes MORE rows
            time.sleep(0.01)
            pd.DataFrame({"a": list(range(10))}).to_csv(target, index=False)

            second = D.csv(rel)
            assert second is not None
            assert len(second) == 10, (
                f"the loader served a stale copy: {len(second)} rows, the file has 10")
        finally:
            if target.exists():
                target.unlink()


def test_the_loader_reads_the_committed_artefacts():
    """The three files the five-panel page's first panel needs must all load."""
    for rel in ("study_20_weave_detector/gate_metrics.csv",
                "study_20_weave_detector/portfolio_claims.csv",
                "study_29_false_alarms/false_alarms.csv"):
        got = D.csv(rel)
        assert got is not None, f"{rel} did not load"
        assert len(got) > 0, f"{rel} loaded empty"


def test_the_source_does_not_cache_the_existence_check():
    """The existence check must be OUTSIDE the cached function.

    A cache whose key is the path alone returns the SAME answer for a file that
    did not exist and a file that appeared later. The check has to run every time.
    """
    src = (ROOT / "dashboard" / "data.py").read_text(encoding="utf-8")
    # the cached function must not be the one that decides whether the file exists
    cached_block = src.split("@st.cache_data", 1)[1]
    cached_block = cached_block.split("\ndef ", 1)[0]
    assert "p.exists()" not in cached_block, (
        "the cached function still contains the existence check: a missing file "
        "will be cached as None")
    # and the mtime must be part of the key, so a re-run invalidates the entry
    assert "mtime_ns" in src, (
        "the cache key must include the file's mtime, or a re-run study keeps "
        "serving the previous run's numbers")
