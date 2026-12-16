"""Trend of the German system imbalance (NRV-Saldo) itself, 2019 - Sep 2026.

Writes outputs/nrv_yearly_stats.csv with, per year: mean, std, 1st/99th percentile,
share of quarter-hours beyond ±1 GW, and the mean for five periods of the day
(German time, start hour inclusive, end hour exclusive):
night 00-06, morning 06-10, midday 10-17, evening 17-21, late 21-24.
Positive = grid short.

    python scripts/nrv_yearly_stats.py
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
from fleetcast.data import TZ, load_rebap  # noqa: E402

PERIODS = {"night_00_06": (0, 6), "morning_06_10": (6, 10), "midday_10_17": (10, 17),
           "evening_17_21": (17, 21), "late_21_24": (21, 24)}


def main() -> None:
    n = load_rebap(ROOT / "data" / "raw" / "nrv_saldo_2019_2026.csv", value_col="Deutschland")
    n = n[~n.index.duplicated()]
    n = n[n.index < pd.Timestamp("2026-10-01", tz=TZ).tz_convert("UTC")]
    loc = n.index.tz_convert(TZ)
    df = pd.DataFrame({"nrv": n.to_numpy(), "year": loc.year, "hour": loc.hour})
    g = df.groupby("year")["nrv"]
    res = pd.DataFrame({
        "mean_mw": g.mean(), "std_mw": g.std(), "p1_mw": g.quantile(0.01), "p99_mw": g.quantile(0.99),
        "pct_beyond_1gw": g.apply(lambda v: 100 * (v.abs() > 1000).mean()),
    })
    for name, (h0, h1) in PERIODS.items():
        res[f"mean_{name}_mw"] = df[(df.hour >= h0) & (df.hour < h1)].groupby("year")["nrv"].mean()
    res = res.round(1)
    out = ROOT / "outputs" / "nrv_yearly_stats.csv"
    res.to_csv(out)
    pd.set_option("display.width", 200)
    print("2026 = Jan-Sep. Positive = grid short.\n")
    print(res.to_string())
    print(f"\nSaved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
