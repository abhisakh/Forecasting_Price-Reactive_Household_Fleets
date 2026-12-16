"""Step 17 - can the model tell a BATTERY from a PV plant, and from ordinary load?

The user asks the sharpest version of the detection question: on grid data
alone, can the model say how many batteries there are AND how much PV,
and can it separate them? A model that detects "something unusual" is not
enough - a supplier switching on a fleet correction because of a cloudy
day has been badly misled.

So this script builds a portfolio where the truth is KNOWN and the parts
are SWAPPED:

  base          the real feeders, no fleet, no extra PV
  +batteries    a herd of price-steered batteries
  +PV           extra rooftop PV, no batteries
  +both         both at once

and asks, for each detector, what it claims. The claims that matter:

  * does it report batteries when there are only PV panels?  (a PV plant
    that charges at midday and exports at noon is NOT a price-following
    battery, and must not be counted as one)
  * does it report batteries when there are neither?          (the phantom)
  * when both are present, does it split them correctly?

PV is generated the way the repo already generates it: the national
day-ahead PV forecast scaled by the portfolio's own PV capacity, with the
per-kWp profile from strategies.home_profiles.

Run: .venv/bin/python scripts/study_9_pv_battery_confound.py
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
from fleetcast import realdata as rd  # noqa: E402
from fleetcast import realstudy as rs  # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402
from fleetcast.models import virtual_battery_forecast  # noqa: E402
from fleetcast.strategies import home_profiles  # noqa: E402

FAMILY_OF = {
    "cheapest_n": "original cheapest-n", "threshold": "original threshold",
    "staggered": "original staggered", "batt_fleet": "evcc battery",
    "optimizer_fleet": "optimiser", "ev_cheapest_fleet": "car cheapest",
    "ev_continuous_fleet": "car continuous", "ev_limit_fleet": "car limit",
}


def family_of(col: str) -> str:
    base = col.split("__")[0]
    return FAMILY_OF.get(base, base)


def detect_nnls(y, data, lib):
    _, W = virtual_battery_forecast(y, lib)
    return W


def detect_joint(y, data, lib):
    _, W = rs.joint_forecast(y, data, lib.to_numpy() / 1000.0, nonneg=True)
    W.columns = lib.columns
    return W


DETECTORS = {"A virtual battery (NNLS)": detect_nnls, "B joint virtual battery": detect_joint}


def claimed(W: pd.DataFrame) -> dict:
    ok = W.notna().all(axis=1)
    if ok.sum() < 30:
        return {}
    fam = {}
    for col, v in W[ok].median().items():
        if v > 0:
            fam[family_of(col)] = fam.get(family_of(col), 0.0) + float(v)
    return fam


def main() -> None:
    data = rs.load_real()
    lib = build_fleet_library(data.price, data.pv_fc)

    # The portfolio's REAL PV, from the feeder metadata: the installed PV and
    # the PV added during the measurement window. The national day-ahead PV
    # forecast gives the per-kWp output shape, so kW of installed PV -> kW of
    # output. This is the repo's own way of modelling PV (strategies.
    # home_profiles), with the capacity taken from the metadata instead of a
    # guess.
    sel = rd.study_c_feeders()
    meta = pd.read_csv(ROOT / "outputs/feederbw/feeder_selection.csv", index_col=0).loc[sel.index]
    pv_now_kw = float(meta["PV_systems_kW"].sum())
    pv_growth_kw = float(meta["PV_systems_growth_kW"].sum())

    pv_per_kwp, _ = home_profiles(data.y_real.index, data.pv_fc)
    pv_now_mw = pv_per_kwp * pv_now_kw / 1000.0
    pv_growth_mw = pv_per_kwp * pv_growth_kw / 1000.0

    print(f"portfolio: {data.homes} homes, peak load {data.y_real.max():.3f} MW")
    print(f"PV installed (metadata): {pv_now_kw:.0f} kW, peak output {pv_now_mw.max():.3f} MW")
    print(f"PV added in the window : {pv_growth_kw:.0f} kW, peak output "
          f"{pv_growth_mw.max():.3f} MW "
          f"({pv_growth_mw.max() / data.y_real.max() * 100:.0f} % of the peak load)")
    print(f"batteries installed (metadata): {meta['batteries_kW'].sum():.0f} kW\n")

    # The truth is the number of devices the simulator ACTUALLY creates:
    # simulate_mix rounds PER STRATEGY, so 371 -> 148 + 111 + 111 = 370.
    n_own = sum(int(round(371 * sh)) for sh in rs.PRICE_SHARES.values())
    herd = rs.price_layer(data, 371)

    # The PV-only case ADDS the panels' output to the measured net import,
    # i.e. the portfolio installs the PV growth and exports it. Adding PV
    # changes the load shape (a daytime dip); a battery herd changes it
    # differently (a night/day cycle). If the detector cannot tell them
    # apart, it will report batteries for a PV-only change.
    scenarios = {
        "base (no fleet, no extra PV)": (data.y_real, 0),
        f"+ {n_own} batteries": (data.y_real + herd, n_own),
        "+ PV growth only (no fleet)": (data.y_real + pv_growth_mw, 0),
        "+ batteries AND PV growth": (data.y_real + herd + pv_growth_mw, n_own),
    }
    print("NOTE: the PV cases ADD the panels' output to the net import (the portfolio")
    print("installs them and exports the surplus), so the net load is comparable")
    print("across cases and the batteries are the only difference in the last one.\n")

    rows = []
    for scen, (y, true_batt) in scenarios.items():
        for detname, fn in DETECTORS.items():
            W = fn(y, data, lib)
            fam = claimed(W)
            tot = sum(fam.values())
            rows.append({"scenario": scen, "detector": detname,
                         "true_batteries": true_batt, "claimed_batteries": tot,
                         "phantom": tot if true_batt == 0 else 0.0,
                         "missed_by": (true_batt - tot) if true_batt else 0.0,
                         "families": "; ".join(f"{k} {v:.0f}" for k, v in sorted(fam.items()))})
    out = pd.DataFrame(rows)

    print("=" * 100)
    print("1. WHAT EACH DETECTOR CLAIMS")
    print("=" * 100)
    print(f"  {'scenario':32s} {'detector':26s} {'true batt':>10s} {'claimed':>9s}")
    for _, r in out.iterrows():
        print(f"  {r.scenario:32s} {r.detector:26s} {r.true_batteries:10d} "
              f"{r.claimed_batteries:9.1f}")
        if r.families:
            print(f"  {'':32s} {'':26s} -> {r.families}")

    print("\n" + "=" * 100)
    print("2. THE CONFOUND: does extra PV get counted as BATTERIES?")
    print("=" * 100)
    print(f"  {'detector':26s} {'claim with PV only':>21s} {'claim with nothing':>20s} "
          f"{'true batteries':>16s}")
    for detname in DETECTORS:
        pv_only = out[(out.scenario == "+ PV growth only (no fleet)")
                      & (out.detector == detname)].iloc[0]
        none = out[(out.scenario == "base (no fleet, no extra PV)") & (out.detector == detname)].iloc[0]
        batt = out[(out.scenario == f"+ {n_own} batteries") & (out.detector == detname)].iloc[0]
        print(f"  {detname:26s} {pv_only.claimed_batteries:21.1f} "
              f"{none.claimed_batteries:20.1f} {batt.true_batteries:16d}")
    print()
    print("  If 'claim with PV only' is close to 'claim with nothing', the detector is")
    print("  not counting PV panels as batteries. If it is close to the true battery")
    print("  count, it cannot tell them apart and the whole claim collapses.")
    print()
    print("  And with BOTH present, the claim should stay near the battery truth: the")
    print("  PV must not inflate it.")

    outdir = ROOT / "outputs" / "study_9_pv_confound"
    outdir.mkdir(parents=True, exist_ok=True)
    out.to_csv(outdir / "claims.csv", index=False, float_format="%.4f")
    print(f"\nSaved to outputs/study_9_pv_confound/claims.csv")


if __name__ == "__main__":
    main()
