"""Study F - what is the forecast improvement worth in euros?

Real FeederBW load shifted by 104 weeks onto Oct 2025 - Oct 2026 (fleetcast/eurostudy.py), a
simulated herd reacting to the real 15-minute day-ahead prices of those days, errors settled at
the real reBAP. Herds (per 1,238 homes):
    own80        80 price-steered batteries (Study C behaviours)   - near-term level for any supplier
    own371       30 % of homes (Study C behaviours)                - stress test
    foreign371   30 % of homes, evcc/EMHASS rules incl. cars (Study D) - stress test
Forecasters: normal forecast (no prices), joint VB with the fleet library, joint VB with the
settings library (Study E's recommended model), + gated boosting (needs scikit-learn), oracle.

Euros per home per year (positive = cost):
    eur_hist_rebap   signed cost at the historical reBAP (the supplier is a price taker)
    eur_100k_herd    signed cost if a national herd of 100,000 such devices, half of them not
                     planned by their suppliers, had shifted reBAP (Step 2's feedback curve)
    eur_exposure     sum of |error| x |reBAP - DA|: how much money is at stake, sign-free
Savings are differences to the normal forecast; also per steered device.
Caveat: signed euros at historical reBAP can favour a worse forecast by luck of sign (Step 7);
exposure and the herd column are the robust comparisons.

Run
    python scripts/study_f_euros.py            (about 30 minutes; boosting needs scikit-learn)
    python scripts/study_f_euros.py --only own80   one herd, preview, nothing saved
Outputs
    outputs/study_f/results.csv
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
from fleetcast import eurostudy as es  # noqa: E402
from fleetcast import improvements as imp  # noqa: E402
from fleetcast import realstudy as rs  # noqa: E402
from fleetcast.foreign import ForeignConfig, simulate_foreign  # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402
from fleetcast.models import _day_codes  # noqa: E402


def main() -> None:
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    pd.set_option("display.width", 220)
    data, market = es.load_shifted()
    print(f"Study F: {data.homes} homes, {data.y_real.index.min():%Y-%m-%d} .. {data.y_real.index.max():%Y-%m-%d} "
          f"(real load shifted by 104 weeks), {len(data.y_real)} quarter-hours with reBAP")
    lib = build_fleet_library(data.price, data.pv_fc)
    lib_s = imp.build_settings_library(data.price, data.pv_fc)
    home_kw = (data.y_real / data.homes * 1000).clip(lower=0)
    base_real = rs.normal_forecast(data.y_real, data)
    keep = (_day_codes(data.y_real.index) >= rs.WARMUP_DAYS) & base_real.notna().to_numpy()
    herds = {"own80": (rs.price_layer(data, 80), 80),
             "own371": (rs.price_layer(data, 371), 371),
             "foreign371": (simulate_foreign(data.price, home_kw, ForeignConfig(n_devices=371))["total"], 371)}
    rows = []
    for name, (herd, n_dev) in herds.items():
        if only and name != only:
            continue
        y = data.y_real + herd
        f = {"normal forecast only (no prices)": rs.normal_forecast(y, data)}
        f["joint VB, fleet library"], _ = rs.joint_forecast(y, data, lib.to_numpy() / 1000, nonneg=True)
        f["joint VB, settings library (recommended)"], _ = rs.joint_forecast(y, data, lib_s.to_numpy() / 1000, nonneg=True)
        try:
            f["settings library + gated boosting"], _ = imp.gated_hybrid(y, data, lib_s.to_numpy(), data.homes)
        except ImportError:
            print("scikit-learn not installed: gated boosting skipped")
        f["oracle (herd known)"] = base_real + herd
        for k, v in f.items():
            r = {"herd": name, "steered_devices": n_dev, "forecast": k,
                 "mae_kw_per_home": float((y - v)[keep].abs().mean() / data.homes * 1000)}
            r.update(es.euros(y, v, market, keep, data.homes, herd / n_dev))
            rows.append(r)
    res = pd.DataFrame(rows).set_index(["herd", "forecast"])
    for col in ["eur_hist_rebap", "eur_100k_herd", "eur_exposure"]:
        normal = res.xs("normal forecast only (no prices)", level="forecast")[col]
        saving = normal.reindex(res.index.get_level_values("herd")).to_numpy() - res[col].to_numpy()
        res[f"{col} | saving per home"] = saving
        res[f"{col} | saving per steered device"] = saving * data.homes / res["steered_devices"].to_numpy()
    print("\nEUR per home per year (positive = cost); savings vs the normal forecast:")
    print(res.round(2).to_string())
    if only:
        print("(--only: preview, nothing saved)")
        return
    out = ROOT / "outputs" / "study_f"
    out.mkdir(parents=True, exist_ok=True)
    res.to_csv(out / "results.csv", float_format="%.4f")
    print("Saved to outputs/study_f/results.csv")


if __name__ == "__main__":
    main()
