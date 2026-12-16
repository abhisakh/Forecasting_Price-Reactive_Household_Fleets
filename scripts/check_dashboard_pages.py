"""Render EVERY dashboard page through Streamlit's AppTest and count what it produced.

A page that renders without an exception but produces NOTHING is not a pass:
a missing data file makes `D.csv()` return None and the page shows a caption
instead of the chart. This counts the elements per page so an empty page is
visible.

Each page is rendered by running its function inside a real Streamlit script
context (a tiny wrapper script per page), because the pages are functions in
one module rather than separate files.

Run: python scripts/check_dashboard_pages.py
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

from streamlit.testing.v1 import AppTest  # noqa: E402

# (the function in pages_content, its title)
PAGES = [
    ("northstar", "North star: finding the hidden fleet"),
    ("overview", "Overview"),
    ("market", "Market context"),
    ("five_panels", "The five panels: end to end"),
    ("synthetic", "A & B: synthetic homes"),
    ("storenet", "Real batteries (StoreNet)"),
    ("weave_detector", "Real meters: precision & recall"),
    ("flatrate", "Price-aware or flat-rate?"),
    ("population", "Does any feeder follow the price?"),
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


def main() -> int:
    failures = []
    print(f"{'page':14s} {'exc':>4s} {'md':>4s} {'cap':>4s} {'tbl':>4s} {'fig':>4s}  verdict")
    print("-" * 74)
    for func, title in PAGES:
        with tempfile.TemporaryDirectory() as tmp:
            wrapper = Path(tmp) / "page.py"
            wrapper.write_text(WRAPPER.format(dashboard=str(ROOT / "dashboard"), func=func))
            at = AppTest.from_file(str(wrapper), default_timeout=180)
            try:
                at.run()
            except Exception:
                failures.append((func, traceback.format_exc()[-700:]))
                print(f"{func:14s} {'--':>4s} {'--':>4s} {'--':>4s} {'--':>4s} {'--':>4s}  "
                      f"FAILED TO RUN")
                continue

            n_exc = len(at.exception)
            n_md = len(at.markdown)
            n_cap = len(at.caption)
            n_tbl = len(at.dataframe)
            try:
                n_fig = len(at.get("plotly_chart"))
            except Exception:
                n_fig = 0
            total = n_md + n_cap + n_tbl + n_fig
            verdict = "ok" if n_exc == 0 and total > 0 else ("EMPTY" if total == 0 else "EXC")
            print(f"{func:14s} {n_exc:4d} {n_md:4d} {n_cap:4d} {n_tbl:4d} {n_fig:4d}  {verdict}")
            if n_exc:
                e = at.exception[0]
                failures.append((func, "".join(traceback.format_exception(
                    type(e.value), e.value, e.exception.__traceback__))[-700:]))
            elif total == 0:
                failures.append((func, "the page rendered nothing"))

    print("-" * 74)
    if failures:
        print(f"{len(failures)} page(s) failed:")
        for func, detail in failures:
            print(f"  {func}:\n      " + detail.replace("\n", "\n      "))
        return 1
    print(f"all {len(PAGES)} pages render with content and no exception")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
