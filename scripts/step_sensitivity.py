"""How much do the herding results depend on the reBAP step at zero?

Compares the supplier's cost with the curve that keeps the ~30 EUR/MWh step where the grid
flips from long to short (default) and with one smooth curve through zero, and reports how
much of the spread shift comes from quarter-hours where the added fleet makes the grid cross zero.

    python scripts/step_sensitivity.py
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fleetcast.balancing import SpreadCurve, counterfactual_spread  # noqa: E402
from fleetcast.data import TZ, load_rebap, load_smard_day_ahead  # noqa: E402
from fleetcast.experiment import persistence_forecast  # noqa: E402
from fleetcast.simulator import FleetConfig, simulate_cheapest_n  # noqa: E402

RAW = ROOT / "data" / "raw"


def main() -> None:
    m = pd.concat([load_smard_day_ahead(RAW / "smard_day_ahead.csv").rename("da"),
                   load_rebap(RAW / "rebap.csv").rename("rebap"),
                   load_rebap(RAW / "nrv_saldo.csv", value_col="Deutschland").rename("nrv")], axis=1, join="inner").dropna()
    spread = m["rebap"] - m["da"]
    curves = {"with step": SpreadCurve(m["nrv"], spread), "no step": SpreadCurve(m["nrv"], spread, keep_step=False)}
    sim = simulate_cheapest_n(m["da"], FleetConfig(n_devices=1000))
    per_dev = sim["fleet_mw"] / 1000
    lag2 = persistence_forecast(sim["fleet_mw"], 2) / 1000
    day = m.index.tz_convert(TZ).normalize()
    keep = day >= day.min() + pd.Timedelta(days=30)
    years = keep.sum() / 96 / 365.25
    rows = []
    for n in (25_000, 50_000, 100_000, 250_000, 500_000):
        extra = per_dev * n * 0.5  # 50 % unplanned
        crosses = np.sign(m["nrv"]) != np.sign(m["nrv"] + extra)
        row = {"national_batteries": n, "pct_qh_crossing_zero": round(100 * crosses[keep].mean(), 1)}
        shift = pd.Series(curves["with step"](m["nrv"] + extra) - curves["with step"](m["nrv"]), index=m.index)
        row["pct_of_abs_shift_from_crossings"] = round(100 * shift[keep][crosses[keep]].abs().sum() / shift[keep].abs().sum(), 1)
        for name, c in curves.items():
            s = counterfactual_spread(spread, m["nrv"], extra, c)
            row[f"blind_{name}"] = round((per_dev * 0.25 * s)[keep].sum() / years, 1)
            row[f"lag2_{name}"] = round(((per_dev - lag2) * 0.25 * s)[keep].sum() / years, 1)
        rows.append(row)
    res = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print("50 % unplanned; EUR per battery per year, positive = cost.\n")
    print(res.to_string(index=False))
    res.to_csv(ROOT / "outputs" / "step_sensitivity.csv", index=False)
    print("\nSaved outputs/step_sensitivity.csv")


if __name__ == "__main__":
    main()
