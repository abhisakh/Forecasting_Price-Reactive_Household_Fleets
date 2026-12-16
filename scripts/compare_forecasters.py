"""Kept for backwards compatibility: runs Study A or B. Prefer the study scripts:
    python scripts/study_a_battery.py
    python scripts/study_b_household.py
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import argparse
import runpy
from pathlib import Path

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--study", choices=["battery", "household"], default="battery")
    script = {"battery": "study_a_battery.py", "household": "study_b_household.py"}[ap.parse_args().study]
    runpy.run_path(str(Path(__file__).with_name(script)), run_name="__main__")
