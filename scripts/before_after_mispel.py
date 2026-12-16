"""Before vs after MiSpeL: one-way versus two-way price-reactive batteries.

Before (to Sep 2026): batteries charge from the grid when cheap but discharge only into
their own house, so the grid sees at most the household's own use (max_export_kw).
After: batteries may also sell back at full power.

For each regime and national fleet size, a share of the fleet's reaction is assumed to be
unplanned; it shifts the system imbalance and reBAP (fitted curve, see balancing.py). The
supplier's price-blind and average-profile forecasts are settled at the shifted reBAP;
a perfect price-aware add-on would have zero cost, so these costs are its maximum saving.

    python scripts/before_after_mispel.py
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fleetcast.balancing import SpreadCurve, counterfactual_spread  # noqa: E402
from fleetcast.data import TZ, load_rebap, load_smard_day_ahead  # noqa: E402
from fleetcast.experiment import average_profile_forecast, persistence_forecast  # noqa: E402
from fleetcast.simulator import FleetConfig, simulate_cheapest_n  # noqa: E402

RAW = ROOT / "data" / "raw"
HOUSE_KW = 0.8  # assumed household use a battery can cover while discharging (evening)
REGIMES = {"before MiSpeL (one-way)": HOUSE_KW, "after MiSpeL (two-way)": None}
NATIONAL = [50_000, 100_000, 250_000, 500_000]
UNPLANNED = 0.5
SIM = 1000


def main() -> None:
    m = pd.concat([load_smard_day_ahead(RAW / "smard_day_ahead.csv").rename("da"),
                   load_rebap(RAW / "rebap.csv").rename("rebap"),
                   load_rebap(RAW / "nrv_saldo.csv", value_col="Deutschland").rename("nrv")], axis=1, join="inner").dropna()
    spread = m["rebap"] - m["da"]
    curve = SpreadCurve(m["nrv"], spread)
    day = m.index.tz_convert(TZ).normalize()
    keep = day >= day.min() + pd.Timedelta(days=30)
    years = keep.sum() / 96 / 365.25

    rows = []
    for regime, cap in REGIMES.items():
        sim = simulate_cheapest_n(m["da"], FleetConfig(n_devices=SIM, max_export_kw=cap))
        per_dev = sim["fleet_mw"] / SIM
        avg = average_profile_forecast(sim["fleet_mw"]) / SIM
        lag2 = persistence_forecast(sim["fleet_mw"], 2) / SIM
        vol = per_dev[keep].abs().sum() * 0.25 / years
        for n in [0] + NATIONAL:
            s = counterfactual_spread(spread, m["nrv"], per_dev * n * UNPLANNED, curve)
            rows.append({
                "regime": regime, "national_batteries": n,
                "grid_mwh_per_battery_year": round(vol, 2),
                "peak_unplanned_gw": round(per_dev.abs().max() * n * UNPLANNED / 1000, 2),
                "eur_blind": round((per_dev * 0.25 * s)[keep].sum() / years, 1),
                "eur_average": round(((per_dev - avg) * 0.25 * s)[keep].sum() / years, 1),
                "eur_lag2": round(((per_dev - lag2) * 0.25 * s)[keep].sum() / years, 1),
            })
    res = pd.DataFrame(rows)
    pd.set_option("display.width", 160)
    print(f"Unplanned share {UNPLANNED:.0%}; household cover before MiSpeL {HOUSE_KW} kW. EUR per battery per year, positive = cost.\n")
    print(res.to_string(index=False))
    res.to_csv(ROOT / "outputs" / "before_after_mispel.csv", index=False)
    print("\nSaved outputs/before_after_mispel.csv")


if __name__ == "__main__":
    main()
