"""Cached loaders for the study outputs. The dashboard only reads files; it never fits a model.

Tables come from the study scripts (outputs/study_*/); the 15-minute series come from
scripts/build_dashboard_data.py (outputs/dashboard/). A missing file returns None and the page
shows how to create it.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"

SHORT = {  # long forecaster names in the CSVs -> names on the charts
    "normal forecast only (no prices)": "Normal forecast (no prices)",
    "blind (normal forecast only)": "Normal forecast (no prices)",
    "joint: normal + virtual battery": "Joint virtual battery (3 curves)",
    "joint VB, original 3 curves": "Joint VB, original 3 curves",
    "joint VB, library": "Joint VB, fleet library",
    "joint VB, fleet library": "Joint VB, fleet library",
    "baseline: joint VB, fleet library": "Joint VB, fleet library",
    "step settings: joint VB, settings library": "Joint VB, settings library",
    "step settings alone: joint VB, settings library": "Joint VB, settings library",
    "joint VB, settings library (recommended)": "Joint VB, settings library (recommended)",
    "joint VB library + GBM (hybrid B)": "Hybrid: VB library + GBM",
    "joint VB + GBM on curves + raw features (hybrid B)": "Hybrid: joint VB + GBM",
    "baseline: hybrid B (always boosted)": "Hybrid: VB + GBM, always boosted",
    "step gating: hybrid B, boosted only with a herd": "Hybrid: VB + GBM, gated",
    "step gating alone (fleet library)": "Hybrid: VB + GBM, gated",
    "combined: settings library + gated boosting": "Combined: settings library + gated GBM",
    "settings library + gated boosting": "Settings library + gated GBM",
    "normal + GBM on raw price features": "Generic ML: normal + GBM on prices",
    "comparison: normal + GBM on raw price features": "Generic ML: normal + GBM on prices",
    "oracle (herd known)": "Oracle (herd known)",
    "oracle (herd known exactly)": "Oracle (herd known)",
    "joint: normal + ridge price features": "Joint ridge on price features",
    "step daytype: joint VB, daytype library": "Joint VB, day-type library",
    "step kalman: joint VB, forgetting tau 7 d": "Joint VB, forgetting 7 d",
    "step kalman: joint VB, forgetting tau 21 d": "Joint VB, forgetting 21 d",
}

TEST_LABEL = {
    "placebo": "Placebo (no herd)", "own_herd": "Own herd", "foreign_herd": "Foreign herd",
    "foreign_jump": "Foreign herd appears overnight", "foreign_ramp": "Foreign herd grows over 4 months",
    "foreign_daytype_herd": "Foreign herd, weekday/weekend habits",
    "heldout_evcc_battery": "Held out: evcc battery", "heldout_optimizer": "Held out: optimiser",
    "heldout_ev_cheapest": "Held out: car cheapest plan", "heldout_ev_continuous": "Held out: car continuous plan",
    "heldout_ev_limit": "Held out: car price limit", "design_default": "Design: default settings",
    "design_grid": "Design: settings grid", "ceiling_true_ranges": "Method ceiling (true ranges)",
    "bound_expected_herd": "Predictability bound (expected herd)",
}


def short(name: str) -> str:
    return SHORT.get(name, name[:1].upper() + name[1:])


@st.cache_data(show_spinner=False)
def _read_csv(path: str, mtime_ns: int, **kw) -> pd.DataFrame:
    """Read a CSV, cached on its PATH AND ITS MTIME.

    The mtime is part of the cache key, so re-running a study changes the key and
    the dashboard picks the new file up without a restart. Without it the cache
    would keep serving the previous run's numbers - a renderer that disagrees with
    the artefact behind it.
    """
    return pd.read_csv(path, **kw)


def csv(rel: str, **kw) -> pd.DataFrame | None:
    """A study output, or None if it has not been built.

    The existence check is OUTSIDE the cache on purpose. A missing file must never
    be cached: the file is often built after the dashboard server started (a study
    re-run, a fresh checkout), and a cached None would keep the page showing
    "artefacts are missing" for ever, even though the file is right there.
    """
    p = OUT / rel
    if not p.exists():
        return None
    return _read_csv(str(p), p.stat().st_mtime_ns, **kw)


@st.cache_data(show_spinner=False)
def _read_series(path: str, mtime_ns: int) -> pd.DataFrame:
    d = pd.read_csv(path, index_col=0)
    d.index = pd.to_datetime(d.index, utc=True).tz_convert("Europe/Berlin")
    return d


def series(rel: str) -> pd.DataFrame | None:
    p = OUT / "dashboard" / rel
    if not p.exists():
        return None
    return _read_series(str(p), p.stat().st_mtime_ns)


@st.cache_data
def wide(rel: str) -> pd.DataFrame | None:
    """Tables with tests as rows and forecasters as columns (Studies D and E) -> long format:
    test, forecaster, mae, pct (herd cost removed, %)."""
    d = csv(rel, index_col=0)
    if d is None:
        return None
    rows = []
    fcs = [c for c in d.columns if "|" not in c]
    for test, r in d.iterrows():
        for f in fcs:
            pct_col = f"{f} | herd cost removed %"
            rows.append({"test": test, "test_label": TEST_LABEL.get(test, test), "forecaster": short(f),
                         "mae": r[f], "pct": r[pct_col] if pct_col in d.columns else float("nan")})
    return pd.DataFrame(rows).dropna(subset=["mae"])
