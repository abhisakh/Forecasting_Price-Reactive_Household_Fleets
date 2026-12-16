"""Step 16 - WHICH model detects the phantom batteries best?

The presentation needs one detector, not four. The repo ships several ways
of estimating a hidden fleet from meter readings, and they have never been
compared on DETECTION rather than on forecast error:

  A. virtual battery      - NNLS of the portfolio total on the library
                             curves. No normal forecast, no calendar.
  B. joint virtual battery - ridge on [normal features | library curves],
                             with the curve weights constrained >= 0.
  C. joint + forgetting   - the same, but old training days count less.

The question this script answers: given the same meter data and the same
library, which of them gets the HERD RIGHT? Not "which forecasts best"
(the studies already answer that) but:

  1. the SIZE of the fleet it claims (devices), against the truth;
  2. the MIX of charging behaviours it claims, against the truth;
  3. what it claims when there is NO price-aware fleet - the PHANTOM
     count, which is the number that matters most for a supplier who
     would switch on a fleet correction on the model's word.

The scenarios cover the cases the user raised:
  - a small fleet (few batteries is hard to see);
  - a fleet where many devices do NOT follow the price;
  - a fleet that is entirely price-independent;
  - the real feeders, which already contain ~552 kW of SELF-CONSUMPTION
    batteries (about 120 devices that follow the PV, not the price) - so
    the "no herd" case is not "no batteries", it is "batteries that do
    not follow the price". That is the right placebo for a price-aware
    detector, and it is what makes Step 8's null result meaningful.

Run: .venv/bin/python scripts/study_8_detector_choice.py
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fleetcast import improvements as imp  # noqa: E402
from fleetcast import realstudy as rs  # noqa: E402
from fleetcast.foreign import ForeignConfig, simulate_foreign  # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402
from fleetcast.models import virtual_battery_forecast  # noqa: E402

# which library column belongs to which charging behaviour. The two
# libraries use different names for the same behaviour, so both are mapped.
FAMILY_OF = {
    "cheapest_n": "original cheapest-n", "threshold": "original threshold",
    "staggered": "original staggered",
    "batt_fleet": "evcc battery", "evcc_battery": "evcc battery",
    "optimizer_fleet": "optimiser", "optimizer": "optimiser",
    "ev_cheapest_fleet": "car cheapest", "ev_cheapest": "car cheapest",
    "ev_continuous_fleet": "car continuous", "ev_continuous": "car continuous",
    "ev_limit_fleet": "car limit", "ev_limit": "car limit",
}


def family_of(col: str) -> str:
    base = col.split("__")[0]
    return FAMILY_OF.get(base, base)


# --------------------------------------------------------------------- detectors
def detect_virtual_battery(y, data, lib):
    """A. NNLS of the total on the library curves. Weights ~ devices."""
    _, W = virtual_battery_forecast(y, lib)
    W.columns = lib.columns
    return W


def detect_joint(y, data, lib):
    """B. Ridge on [normal features | curves], curve weights >= 0."""
    _, W = rs.joint_forecast(y, data, lib.to_numpy() / 1000.0, nonneg=True)
    W.columns = lib.columns
    return W


def detect_joint_forgetting(y, data, lib, tau=21.0):
    """C. The joint VB with old training days down-weighted."""
    _, W = imp.joint_forecast_forgetting(y, data, lib.to_numpy() / 1000.0, tau_days=tau)
    W.columns = lib.columns
    return W


DETECTORS = {
    "A virtual battery (NNLS)": detect_virtual_battery,
    "B joint virtual battery": detect_joint,
    "C joint + forgetting": detect_joint_forgetting,
}

# nnls_small tries EVERY subset of the columns, so it is 2^k. With 21
# columns that is two million least-squares fits per refit - hours. The
# NNLS detector is therefore only run on libraries small enough for it,
# and the reason is recorded in the output rather than hidden.
MAX_NNLS_COLUMNS = 10


def summarise(W: pd.DataFrame) -> dict:
    """Median learned device count per family over the scored days."""
    ok = W.notna().all(axis=1)
    if ok.sum() < 30:
        return {}
    fam = {}
    for col, v in W[ok].median().items():
        if v <= 0:
            continue
        fam[family_of(col)] = fam.get(family_of(col), 0.0) + float(v)
    return fam


def main() -> None:
    data = rs.load_real()
    home_kw = (data.y_real / data.homes * 1000).clip(lower=0)
    lib_fleet = build_fleet_library(data.price, data.pv_fc)
    lib_settings = imp.build_settings_library(data.price, data.pv_fc)
    lib_original = data.responses

    print(f"real feeders: {len(data.y_real)} quarter-hours, {data.homes} homes, "
          f"{data.y_real.index[0].date()} to {data.y_real.index[-1].date()}")
    print("libraries: original 3 curves, fleet library 8 curves, settings library 21 curves")
    print(f"(the NNLS detector is skipped on the settings library: its subset search "
          f"is 2^k, so >{MAX_NNLS_COLUMNS} columns is not computable)\n")

    # A 'passive' device: one that charges and discharges on a fixed clock,
    # ignoring the price. The repo's ev_continuous family is close to that
    # (a charging block that ends at departure), so it is used for the
    # "many devices do not follow the price" case.
    passive = simulate_foreign(data.price, home_kw,
                               ForeignConfig(n_devices=371,
                                             shares={"ev_continuous": 1.0},
                                             seed=11))["total"]

    # The truth is derived from the simulator's own rounding, so the label
    # can never drift from it: simulate_mix rounds PER STRATEGY, so a request
    # for 371 devices actually simulates 148 + 111 + 111 = 370.
    def own_truth(n: int) -> tuple[str, dict]:
        per = {s: int(round(n * sh)) for s, sh in rs.PRICE_SHARES.items()}
        # the family labels MUST match FAMILY_OF, or a family's truth and its
        # claim land in two different rows (cheapest_n was "original cheapest n"
        # here and "original cheapest-n" there, so both sides read zero)
        return sum(per.values()), {family_of(s): float(v) for s, v in per.items()}

    n80, truth80 = own_truth(80)
    n371, truth371 = own_truth(371)

    scenarios = {
        # name: (load the meters show, truth {family: devices})
        "no price-aware fleet (placebo)": (data.y_real, {}),
        f"{n80} price-aware devices": (
            data.y_real + rs.price_layer(data, 80), truth80),
        f"{n371} price-aware devices": (
            data.y_real + rs.price_layer(data, 371), truth371),
        "370 foreign devices": (
            data.y_real + simulate_foreign(data.price, home_kw, ForeignConfig(n_devices=371))["total"],
            {FAMILY_OF.get(k, k): float(int(round(371 * v)))
             for k, v in ForeignConfig().shares.items()}),
        "371 devices, none price-aware": (
            data.y_real + passive,
            {"car continuous": 371.0}),
        "80 devices, half not price-aware": (
            data.y_real + rs.price_layer(data, 40)
            + simulate_foreign(data.price, home_kw,
                               ForeignConfig(n_devices=40, shares={"ev_continuous": 1.0}, seed=13))["total"],
            {**{family_of(s): float(int(round(40 * sh)))
                for s, sh in rs.PRICE_SHARES.items()}, "car continuous": 40.0}),
    }

    libs = {"original 3 curves": lib_original,
            "fleet library (8 curves)": lib_fleet,
            "settings library (21 curves)": lib_settings}
    rows = []
    for scen, (y, truth) in scenarios.items():
        for libname, lib in libs.items():
            for detname, fn in DETECTORS.items():
                if detname.startswith("A ") and lib.shape[1] > MAX_NNLS_COLUMNS:
                    rows.append({"scenario": scen, "library": libname, "detector": detname,
                                 "skipped": f"NNLS subset search is 2^{lib.shape[1]}"})
                    continue
                t0 = time.time()
                W = fn(y, data, lib)
                fam = summarise(W)
                tot = sum(fam.values())
                true_tot = sum(truth.values())
                rows.append({
                    "scenario": scen, "library": libname, "detector": detname,
                    "true_devices": true_tot, "claimed_devices": tot,
                    "phantom_devices": tot if not truth else 0.0,
                    "size_error_pct": (tot - true_tot) / true_tot * 100 if true_tot else float("nan"),
                    "seconds": time.time() - t0,
                })
                for f in sorted(set(fam) | set(truth)):
                    rows.append({"scenario": scen, "library": libname, "detector": detname,
                                 "family": f, "true_devices": truth.get(f, 0.0),
                                 "claimed_devices": fam.get(f, 0.0),
                                 "claimed_minus_true": fam.get(f, 0.0) - truth.get(f, 0.0)})

    summary = pd.DataFrame([r for r in rows if "family" not in r])
    per_fam = pd.DataFrame([r for r in rows if "family" in r])

    print("=" * 108)
    print("1. FLEET SIZE: what each detector claims, against the truth")
    print("=" * 108)
    for libname in libs:
        print(f"\n  --- {libname} ---")
        print(f"    {'scenario':34s} {'detector':26s} {'true':>7s} {'claimed':>8s} {'error':>9s}")
        d = summary[summary.library == libname]
        for scen in scenarios:
            for detname in DETECTORS:
                r = d[(d.scenario == scen) & (d.detector == detname)]
                if r.empty:
                    continue
                r = r.iloc[0]
                if isinstance(r.get("skipped"), str):
                    print(f"    {scen:34s} {detname:26s} {'skipped':>7s} {'':>8s} "
                          f"{r['skipped']:>9s}")
                    continue
                err = f"{r.size_error_pct:+.1f} %" if np.isfinite(r.size_error_pct) else "—"
                print(f"    {scen:34s} {detname:26s} {r.true_devices:7.0f} "
                      f"{r.claimed_devices:8.1f} {err:>9s}")

    print("\n" + "=" * 108)
    print("2. THE PHANTOM COUNT: what it claims when there is NO price-aware fleet")
    print("=" * 108)
    print("   (the real feeders already hold ~552 kW of self-consumption batteries,")
    print("    ~120 devices that follow the PV rather than the price)")
    print(f"\n    {'library':28s} {'detector':26s} {'phantom devices':>16s}")
    for libname in libs:
        d = summary[(summary.library == libname)
                    & (summary.scenario == "no price-aware fleet (placebo)")]
        for _, r in d.iterrows():
            if isinstance(r.get("skipped", None), str):
                print(f"    {libname:28s} {r.detector:26s} {'skipped':>16s}")
                continue
            print(f"    {libname:28s} {r.detector:26s} {r.phantom_devices:16.1f}")

    print("\n" + "=" * 108)
    print("3. THE MIX: does it get the charging behaviours right?")
    print("=" * 108)
    for libname in libs:
        print(f"\n  --- {libname} ---")
        for scen in ["370 foreign devices", "371 devices, none price-aware"]:
            d = per_fam[(per_fam.library == libname) & (per_fam.scenario == scen)]
            if d.empty:
                continue
            print(f"    {scen}:")
            for detname in DETECTORS:
                dd = d[d.detector == detname]
                if dd.empty:
                    continue
                parts = [f"{r.family.split()[-1]} {r.claimed_devices:.0f}/{r.true_devices:.0f}"
                         for _, r in dd.iterrows() if r.claimed_devices > 0.5 or r.true_devices > 0]
                print(f"      {detname:26s} " + "  ".join(parts))

    print("\n" + "=" * 108)
    print("4. THE SCORE: size error and phantom count, side by side")
    print("=" * 108)
    print(f"    {'library':28s} {'detector':26s} {'mean size err':>14s} {'phantom':>9s}")
    for libname in libs:
        d = summary[summary.library == libname]
        for detname in DETECTORS:
            dd = d[d.detector == detname]
            if dd.empty:
                continue
            dd = dd[dd["true_devices"] > 0]
            if dd.empty:
                continue
            ph = d[(d.detector == detname)
                   & (d.scenario == "no price-aware fleet (placebo)")]
            phv = (float(ph.phantom_devices.iloc[0])
                   if len(ph) and isinstance(ph.iloc[0].get("skipped", None), str) is False
                   else float("nan"))
            print(f"    {libname:28s} {detname:26s} {dd.size_error_pct.mean():13.1f} % "
                  f"{phv:9.1f}")

    out = ROOT / "outputs" / "study_8_detector_choice"
    out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(out / "summary.csv", index=False, float_format="%.4f")
    per_fam.to_csv(out / "per_family.csv", index=False, float_format="%.4f")
    print(f"\nSaved to outputs/study_8_detector_choice/ (2 files)")


if __name__ == "__main__":
    main()
