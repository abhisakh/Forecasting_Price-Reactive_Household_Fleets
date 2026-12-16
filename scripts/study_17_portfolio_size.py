"""Step 27 - HOW MANY HOMES DOES THE METHOD NEED? (the control for the StoreNet result)

The StoreNet test has 20 households and the model failed there. The suspicion is not
the Irish data but the PORTFOLIO SIZE: the normal forecast (the supplier's own forecast,
which must not see the price) has to absorb the ordinary load before the fleet's
signature can be read out of what is left. With few homes the ordinary load does not
average out, the normal forecast fits badly, and the battery curves start absorbing
ordinary load instead of batteries.

This ladder measures that on REAL German data, by building portfolios of increasing
size out of the same 26 feeders:

  portfolio size -> homes -> the normal forecast's R2 and MAE

If R2 rises with the size and saturates, the method has a floor, and any dataset
smaller than that floor cannot validate it however good its battery channels are.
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

from fleetcast import realdata as rd  # noqa: E402
from fleetcast import realstudy as rs  # noqa: E402

OUT = ROOT / "outputs" / "study_17_portfolio_size"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    sel = rd.study_c_feeders()
    qh = rd.load_feeders_15min()[sel.index.tolist()]
    gap_report: dict = {}
    filled, share = rd.fill_feeder_gaps(qh, gap_report)
    idx = filled.index
    price = rd.load_prices_hourly().reindex(idx, method="ffill")
    pv_fc = rd.national_pv_forecast_qh(idx)
    temp = rd.temperature_qh(idx, sel.index.tolist())

    homes = sel["housing_units"].to_numpy()
    # the feeders in ascending order of size, so the ladder is a growing portfolio
    order = np.argsort(homes)

    rows = []
    for k in (1, 2, 4, 8, 16, 26):
        take = order[:k]
        y = filled.iloc[:, take].sum(axis=1) / 1000.0
        n_homes = int(homes[take].sum())
        X = rs.normal_features(y.index, pv_fc, temp, rs.PV_SCALE_MW, "Europe/Berlin")
        yy = y.to_numpy()
        beta = np.linalg.solve(X.T @ X + 0.1 * np.eye(X.shape[1]), X.T @ yy)
        resid = yy - X @ beta
        r2 = 1 - resid.var() / yy.var()
        rows.append({
            "feeders": k, "homes": n_homes,
            "load_kw": float(y.mean() * 1000),
            "zero_mae_w": float(np.abs(yy).mean() * 1000),
            "normal_r2": float(r2),
            "normal_mae_w": float(np.abs(resid).mean() * 1000),
            "normal_mae_pct": float(np.abs(resid).mean() / np.abs(yy).mean()),
        })
        print(f"{k:2d} feeders  {n_homes:5d} homes  load {y.mean()*1000:8.1f} kW  "
              f"R2 {r2:.4f}  MAE {np.abs(resid).mean()*1000:7.1f} W "
              f"({np.abs(resid).mean()/np.abs(yy).mean()*100:5.1f} % of the load)")

    df = pd.DataFrame(rows)
    df.to_csv(OUT / "ladder.csv", index=False, float_format="%.6f")
    print(f"\nSaved to outputs/study_17_portfolio_size/ladder.csv")


if __name__ == "__main__":
    main()
