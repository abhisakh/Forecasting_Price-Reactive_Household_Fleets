"""Precompute the time series the dashboard shows (the dashboard itself never fits a model).

Parts (each writes one file to outputs/dashboard/; run all, or one with --part NAME):
    c_series      Study C: real load, simulated herd (80 and 371 batteries), the supplier's normal
                  forecast and the joint virtual battery, per home, 15 min   -> c_series.csv.gz
    d_series      Study D: foreign herd (371 devices), normal forecast, 3-curve VB and settings
                  library, per home, 15 min                                 -> d_series.csv.gz
    e_jump        Study E: the foreign herd switches on on day 365; daily MAE per model
                  (gradient boosting only if scikit-learn is installed)    -> e_jump_daily.csv
    d_counts      learned counts per software family over time (settings library, foreign herd)
                                                                            -> d_counts_daily.csv

Run
    python scripts/build_dashboard_data.py            (all parts, about 10-15 minutes)
    python scripts/build_dashboard_data.py --part c_series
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
from fleetcast import improvements as imp  # noqa: E402
from fleetcast import realstudy as rs  # noqa: E402
from fleetcast.foreign import ForeignConfig, simulate_foreign  # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402
from fleetcast.models import _day_codes, gbm_features  # noqa: E402

OUT = ROOT / "outputs" / "dashboard"
FAMILY_OF = {"evcc_battery": "evcc battery", "optimizer": "optimiser (EMHASS-style)",
             "ev_cheapest": "car: cheapest plan", "ev_continuous": "car: continuous plan",
             "ev_limit": "car: price limit", "cheapest_n": "original curves",
             "threshold": "original curves", "staggered": "original curves"}


def per_home(s: pd.Series, homes: int) -> pd.Series:
    return (s / homes * 1000).round(4)  # MW -> kW per home


def part_c_series(data) -> None:
    out = {"real_load": per_home(data.y_real, data.homes),
           "normal_no_herd": per_home(rs.normal_forecast(data.y_real, data), data.homes)}
    for n in (80, 371):
        herd = rs.price_layer(data, n)
        y = data.y_real + herd
        vb, _ = rs.joint_forecast(y, data, data.responses.to_numpy() / 1000, nonneg=True)
        out[f"herd_{n}"] = per_home(herd, data.homes)
        out[f"normal_{n}"] = per_home(rs.normal_forecast(y, data), data.homes)
        out[f"vb_{n}"] = per_home(vb, data.homes)
    pd.DataFrame(out).to_csv(OUT / "c_series.csv.gz", index_label="utc")


def foreign_herd(data) -> pd.Series:
    home_kw = (data.y_real / data.homes * 1000).clip(lower=0)
    return simulate_foreign(data.price, home_kw, ForeignConfig(n_devices=371))["total"]


def part_d_series(data) -> None:
    herd = foreign_herd(data)
    y = data.y_real + herd
    lib_s = imp.build_settings_library(data.price, data.pv_fc)
    vb3, _ = rs.joint_forecast(y, data, data.responses.to_numpy() / 1000, nonneg=True)
    vbs, _ = rs.joint_forecast(y, data, lib_s.to_numpy() / 1000, nonneg=True)
    pd.DataFrame({"real_load": per_home(data.y_real, data.homes), "herd": per_home(herd, data.homes),
                  "normal": per_home(rs.normal_forecast(y, data), data.homes),
                  "vb_3_curves": per_home(vb3, data.homes), "vb_settings_library": per_home(vbs, data.homes)}
                 ).to_csv(OUT / "d_series.csv.gz", index_label="utc")


def part_d_counts(data) -> None:
    herd = foreign_herd(data)
    y = data.y_real + herd
    lib_s = imp.build_settings_library(data.price, data.pv_fc)
    _, W = rs.joint_forecast(y, data, lib_s.to_numpy() / 1000, nonneg=True)
    W.columns = lib_s.columns
    fam = W.T.groupby([FAMILY_OF.get(c.split("__")[0], c.split("__")[0]) for c in W.columns]).sum().T
    days = pd.Series(data.y_real.index.tz_convert("Europe/Berlin").normalize().unique())
    fam.index = days.dt.strftime("%Y-%m-%d").to_numpy()[: len(fam)]
    fam.round(2).to_csv(OUT / "d_counts_daily.csv", index_label="day")


def part_e_jump(data) -> None:
    full = foreign_herd(data)
    herd = full * imp.ramp(full.index, 365, 365)
    y = data.y_real + herd
    lib = build_fleet_library(data.price, data.pv_fc)
    lib_s = imp.build_settings_library(data.price, data.pv_fc)
    f = {"normal forecast": rs.normal_forecast(y, data)}
    f["virtual battery (fleet library)"], _ = rs.joint_forecast(y, data, lib.to_numpy() / 1000, nonneg=True)
    f["virtual battery (settings library)"], _ = rs.joint_forecast(y, data, lib_s.to_numpy() / 1000, nonneg=True)
    try:
        f["generic ML (gradient boosting)"] = rs.boost_residual(y, f["normal forecast"], gbm_features(data.price, data.pv_fc))
    except ImportError:
        print("scikit-learn not installed: gradient boosting left out of e_jump")
    day = _day_codes(y.index)
    rows = {k: pd.Series((y - v).abs().to_numpy() / data.homes * 1000).groupby(day).mean() for k, v in f.items()}
    res = pd.DataFrame(rows).round(4)
    res.index.name = "day_index"
    res.insert(0, "days_after_change", res.index - 365)
    res.to_csv(OUT / "e_jump_daily.csv")


PARTS = {"c_series": part_c_series, "d_series": part_d_series, "d_counts": part_d_counts, "e_jump": part_e_jump}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    only = sys.argv[sys.argv.index("--part") + 1] if "--part" in sys.argv else None
    data = rs.load_real()
    for name, fn in PARTS.items():
        if only and name != only:
            continue
        print(f"building {name} ...", flush=True)
        fn(data)
    print(f"done: {sorted(p.name for p in OUT.iterdir())}")


if __name__ == "__main__":
    main()
