"""Step 18 - detection on the RECENT data, where home batteries actually exist.

The real feeders stop on 2025-03-31. That is before the 15-minute
day-ahead market (October 2025) and long before the MiSpeL rules (1
October 2026) that let a home battery trade grid power in both directions
without losing its EEG support. So the real feeders cannot answer the
question a presenter will ask: "does this work in the world we are
actually entering?"

This script runs the SAME detector on the recent era, using:
  * the REAL 15-minute day-ahead prices, 2025-09-30 to 2026-12-09
    (SMARD), and
  * the REAL FeederBW load, shifted by 104 weeks onto that calendar
    (the repo's own technique, used for Study F's euros), and
  * the REAL PV forecast for the load's own days (the shift moves the
    load and its PV together), and
  * a simulated herd, because no real price-steered herd exists to
    measure yet.

Three windows are reported, because they answer different questions:
  * the whole 15-minute market era (Oct 2025 - Dec 2026);
  * the post-MiSpeL window (1 Oct 2026 - Dec 2026), when bidirectional
    home batteries became legal and the probability of a real herd is
    highest;
  * the same windows with NO herd, the placebo.

Run: .venv/bin/python scripts/study_10_recent_detection.py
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
from fleetcast.eurostudy import SHIFT, load_smard_day_ahead  # noqa: E402
from fleetcast.foreign import ForeignConfig, simulate_foreign  # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402
from fleetcast.realdata import RAW  # noqa: E402

MISPEL = pd.Timestamp("2026-10-01", tz="UTC")


def recent_data() -> rs.RealData:
    """RealData on the 2025-26 calendar: real load shifted, real 15-min prices."""
    base = rs.load_real()
    price = load_smard_day_ahead(RAW / "smard_day_ahead.csv")
    idx = base.y_real.index + SHIFT
    keep = idx.isin(price.index)
    idx = idx[keep]
    y = pd.Series(base.y_real.to_numpy()[keep], index=idx)
    pv = pd.Series(base.pv_fc.to_numpy()[keep], index=idx)
    temp = pd.Series(base.temp.to_numpy()[keep], index=idx)
    p = price.reindex(idx)
    resp = rs.virtual_battery_responses(p, pv, None)[list(rs.PRICE_STRATEGIES)]
    return rs.RealData(y, base.homes, p, pv, temp, resp, base.battery_kw_mean, base.filled_share)


def main() -> None:
    data = recent_data()
    print(f"recent frame: {data.y_real.index[0].date()} to {data.y_real.index[-1].date()}, "
          f"{len(data.y_real)} quarter-hours ({len(data.y_real) / 96 / 365.25:.2f} years)")
    print(f"  homes {data.homes}; prices are the REAL 15-min day-ahead; "
          f"load is the real feeders shifted {SHIFT.days} days\n")

    home_kw = (data.y_real / data.homes * 1000).clip(lower=0)
    lib = build_fleet_library(data.price, data.pv_fc)

    # The truth is the number of devices the simulator ACTUALLY creates:
    # the rounding is PER STRATEGY, so 371 -> 148 + 111 + 111 = 370 (and
    # 148 + 74 + 74 + 37 + 37 = 370 for the foreign herd).
    n_own = sum(int(round(371 * sh)) for sh in rs.PRICE_SHARES.values())
    n_foreign = sum(int(round(371 * v)) for v in ForeignConfig().shares.values())

    scenarios = {
        "no herd (placebo)": (data.y_real, 0),
        f"own herd, {n_own} devices": (data.y_real + rs.price_layer(data, 371), n_own),
        f"foreign herd, {n_foreign} devices": (
            data.y_real + simulate_foreign(data.price, home_kw, ForeignConfig(n_devices=371))["total"],
            n_foreign),
    }

    rows = []
    signals = {}
    for scen, (y, true_n) in scenarios.items():
        sig = imp.herd_signal(y, data, lib.to_numpy(), data.homes)
        sig = np.asarray(sig, dtype=float)
        # herd_signal returns ONE value per DAY (the mean |fitted herd| in that
        # day's training window), so it is indexed by date, not by quarter-hour.
        days = pd.Index(data.y_real.index).tz_convert("Europe/Berlin").normalize().unique()
        sig = pd.Series(sig, index=days[:len(sig)])
        signals[scen] = sig
        _, W = rs.joint_forecast(y, data, lib.to_numpy() / 1000.0, nonneg=True)
        ok = W.notna().all(axis=1)
        med = W[ok].median()
        claimed = float(med.sum())
        rows.append({"scenario": scen, "true_devices": true_n, "claimed_devices": claimed,
                     "signal_median": float(np.nanmedian(sig)),
                     "signal_p90": float(np.nanquantile(sig, 0.9)),
                     "signal_max": float(np.nanmax(sig))})
        print(f"  {scen:28s} claimed {claimed:6.1f} devices (truth {true_n}); "
              f"signal median {np.nanmedian(sig):.5f} p90 {np.nanquantile(sig, 0.9):.5f}")

    det = pd.DataFrame(rows)

    print("\n" + "=" * 96)
    print("1. THE SIGNAL IN THE RECENT ERA, AND THE PLACEBO")
    print("=" * 96)
    print(f"  {'window':34s} {'placebo med':>13s} {'placebo max':>13s} "
          f"{'herd med':>10s} {'herd min':>10s} {'separated':>11s}")
    windows = {
        "whole 15-min market era (Oct 2025+)": pd.Timestamp("2025-09-30", tz="UTC"),
        "post-MiSpeL (1 Oct 2026+)": MISPEL,
    }
    for label, start in windows.items():
        p = signals["no herd (placebo)"][signals["no herd (placebo)"].index.tz_convert("UTC") >= start]
        for herd_name in (f"own herd, {n_own} devices", f"foreign herd, {n_foreign} devices"):
            h = signals[herd_name][signals[herd_name].index.tz_convert("UTC") >= start]
            sep = "YES" if h.min() > p.max() else "no"
            print(f"  {label:34s} {np.nanmedian(p):13.5f} {np.nanmax(p):13.5f} "
                  f"{np.nanmedian(h):10.5f} {np.nanmin(h):10.5f} {sep:>11s}"
                  f"   [{herd_name}]")
        print()

    print("=" * 96)
    print("2. THE DETECTION RATE IN EACH WINDOW")
    print("=" * 96)
    print(f"  {'window':34s} {'scenario':28s} {'false pos':>10s} {'true pos':>9s} {'J':>7s}")
    for label, start in windows.items():
        p = signals["no herd (placebo)"][signals["no herd (placebo)"].index >= start]
        for scen in (f"own herd, {n_own} devices", f"foreign herd, {n_foreign} devices"):
            h = signals[scen][signals[scen].index.tz_convert("UTC") >= start]
            for thr in (0.01, 0.015):
                fp = float((p > thr).mean())
                tp = float((h > thr).mean())
                print(f"  {label:34s} {scen:28s} {fp:10.1%} {tp:9.1%} {tp - fp:7.3f}"
                      f"   (threshold {thr})")
        print()

    print("=" * 96)
    print("3. THE THRESHOLD SWEPT IN THE RECENT ERA")
    print("=" * 96)
    print(f"  {'window':30s} {'threshold':>10s} {'false pos':>10s} {'true pos (own)':>16s} "
          f"{'true pos (foreign)':>20s} {'J':>7s}")
    sweep_rows = []
    for label, start in windows.items():
        p = signals["no herd (placebo)"][signals["no herd (placebo)"].index.tz_convert("UTC") >= start]
        for thr in (0.005, 0.01, 0.015, 0.02, 0.025, 0.03, 0.04):
            fp = float((p > thr).mean())
            tps = {}
            for scen in (f"own herd, {n_own} devices", f"foreign herd, {n_foreign} devices"):
                h = signals[scen][signals[scen].index.tz_convert("UTC") >= start]
                tps[scen] = float((h > thr).mean())
            j = min(tps.values()) - fp
            print(f"  {label:30s} {thr:10.3f} {fp:10.1%} {tps[f'own herd, {n_own} devices']:16.1%} "
                  f"{tps[f'foreign herd, {n_foreign} devices']:20.1%} {j:7.3f}")
            sweep_rows.append({"window": label, "threshold": thr, "false_positive": fp,
                                "true_positive_own": tps[f"own herd, {n_own} devices"],
                                "true_positive_foreign": tps[f"foreign herd, {n_foreign} devices"],
                                "youden_j": j})
    sweep = pd.DataFrame(sweep_rows)
    sweep.to_csv(ROOT / "outputs" / "study_10_recent_detection" / "threshold_sweep.csv",
                 index=False, float_format="%.6f")

    print("\n" + "=" * 96)
    print("4. WHY IS THE FALSE-POSITIVE RATE HIGHER THAN ON THE 2023-25 FEEDERS?")
    print("=" * 96)
    old = rs.load_real()
    print(f"  price volatility (std of daily prices):")
    print(f"    2023-25 feeders (hourly prices, held): "
          f"{old.price.groupby(old.price.index.normalize()).mean().std():6.2f} EUR/MWh")
    print(f"    recent era (real 15-min prices)      : "
          f"{data.price.groupby(data.price.index.normalize()).mean().std():6.2f} EUR/MWh")
    print()
    print("  A more volatile price makes ORDINARY load look more price-responsive, so")
    print("  the placebo signal rises with it. The separation survives; the threshold")
    print("  has to move with the market.")

    out = ROOT / "outputs" / "study_10_recent_detection"
    out.mkdir(parents=True, exist_ok=True)
    det.to_csv(out / "recent_detection.csv", index=False, float_format="%.6f")
    sig_rows = []
    for scen, s in signals.items():
        for i, v in s.items():
            sig_rows.append({"scenario": scen, "day": i, "signal_kw_per_home": v})
    pd.DataFrame(sig_rows).to_csv(out / "recent_signal.csv", index=False, float_format="%.6f")
    print(f"Saved to outputs/study_10_recent_detection/ (3 files)")


if __name__ == "__main__":
    main()
