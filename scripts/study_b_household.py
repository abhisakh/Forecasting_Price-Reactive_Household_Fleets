"""Study B - realistic meter totals (household load, rooftop PV, batteries, noise).

Question
    Does the ranking of forecasters survive when the batteries are hidden inside a real-looking
    meter total that also contains household consumption, rooftop solar and randomness?

Setup
    Same fleet and period as Study A. Meter total:
        y = household load - rooftop PV + battery effect + noise
    Household load: household-style shape x each home's annual use (3,000-6,000 kWh).
    Rooftop PV: every home 6-12 kWp, actual national PV per effective kWp (about 1,000 kWh/kWp/yr).
    Noise: independent per quarter-hour (~0.35 kW per home, averaging out as sqrt(n)) plus a
    day-level component of ±3 %.
    Supplier's normal forecast (known before the day): annual use x household shape, minus
    known kWp x the day-ahead PV forecast. Every forecaster models y minus this forecast.

How to read it
    The oracle knows the batteries exactly but still uses the day-ahead PV forecast, so its error
    is not zero (about 0.08 kW per home: PV forecast error 0.07, noise 0.01). That floor is set by
    the PV forecast, not by the batteries, so "% vs blind" compresses; use
    pct_of_reducible_error_removed to compare forecasters across studies.

Run
    python scripts/study_b_household.py        (gradient boosting and hybrids need scikit-learn)

Outputs
    outputs/study_b/results.csv, learned_mix.csv, heldout.csv, virtual_battery_weights_per_day.csv
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fleetcast.data import TZ  # noqa: E402
from fleetcast.evaluation import Study, load_context, report_and_save, run_study  # noqa: E402
from fleetcast.strategies import EFFECTIVE_PV_GW, house_shape  # noqa: E402


def meter_noise(index: pd.DatetimeIndex, n_homes: int, seed: int = 1) -> np.ndarray:
    """Household randomness on the portfolio total (MW)."""
    rng = np.random.default_rng(seed)
    white = rng.normal(0, 0.35 * np.sqrt(n_homes), len(index)) / 1000.0
    day = pd.factorize(index.tz_convert(TZ).normalize())[0]
    level = rng.normal(0, 0.03, day.max() + 1)[day] * n_homes * 4500 / 8766 / 1000.0
    return white + level


def build(ctx) -> Study:
    sim, idx, n = ctx.sim, ctx.market.index, ctx.cfg.n_devices
    y = sim["house_mw"] - sim["pv_mw"] + sim["total"] + meter_noise(idx, n)
    pv_fc_per_kwp = (ctx.smard["pv_fc"].reindex(idx).interpolate().fillna(0.0) / (EFFECTIVE_PV_GW * 1000)).clip(lower=0)
    base_fc = (house_shape(idx) * sim.attrs["total_kwh"] / 8766.0 / 1000.0
               - pv_fc_per_kwp * sim.attrs["total_kwp"] / 1000.0)
    notes = ["\nOracle error is the floor set by the PV forecast and noise, not by the batteries; "
             "compare forecasters with pct_of_reducible_error_removed."]
    return Study(name="study_b", title="Study B: household load - rooftop PV + batteries + noise",
                 y=y, base_fc=base_fc, notes=notes)


if __name__ == "__main__":
    ctx = load_context()
    study = build(ctx)
    report_and_save(study, run_study(ctx, study))
