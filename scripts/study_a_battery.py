"""Study A - battery effect only (the clean forecaster comparison).

Question
    How well can each forecaster predict a hidden, mixed battery fleet from portfolio totals,
    if everything else in the portfolio (household load, rooftop PV) were forecast perfectly?

Setup
    1,000 homes with batteries: 30 % cheapest-N, 20 % threshold, 20 % staggered VPP, 30 % solar
    self-consumption (src/fleetcast/strategies.py), on real 15-minute day-ahead prices and real
    PV, 1 Oct 2025 - 31 Oct 2026; scored over the 366 days from 31 Oct 2025.
    Meter total y = batteries' grid effect only; supplier's normal forecast = 0.

Caveat
    For self-consumption homes the battery effect is a difference to the same home without a
    battery, the other strategies are absolute grid power. Mixing them is coherent only because
    this study assumes the supplier forecasts household load and PV perfectly (Study B drops that).

Run
    python scripts/study_a_battery.py          (gradient boosting and hybrids need scikit-learn)

Outputs
    outputs/study_a/results.csv, learned_mix.csv, heldout.csv, virtual_battery_weights_per_day.csv
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fleetcast.evaluation import Study, load_context, report_and_save, run_study  # noqa: E402


def build(ctx) -> Study:
    y = ctx.sim["total"]
    return Study(name="study_a", title="Study A: battery effect only", y=y, base_fc=y * 0.0)


if __name__ == "__main__":
    ctx = load_context()
    study = build(ctx)
    report_and_save(study, run_study(ctx, study))
