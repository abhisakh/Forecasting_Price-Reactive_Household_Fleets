"""Step 19 - precision and recall, because the herd is a RARE event.

The user is right, and the point is sharper than "the data is imbalanced".
Two different things are imbalanced, and they need different metrics:

A. THE DECISION IS RARE-EVENT. The gate is a binary decision the supplier
   acts on every day: "is there a price-aware herd? switch the fleet
   correction on / leave it off". A herd is present on a MINORITY of days
   (before the rules change, on none of them). So:
     - ACCURACY is a useless metric. A gate that always answers "no herd"
       scores 90 % accuracy when the herd is present on 10 % of days.
     - PRECISION is the operational number. "When it says there is a herd,
       how often is it right?" A supplier who switches on the correction
       on a false positive has been misled.
     - RECALL is the other half. "When there IS a herd, how often does it
       notice?"
   Youden's J (which the repo reports) is a BALANCED metric: it weights a
   false positive and a missed herd equally. That is right for comparing
   thresholds and wrong for deciding whether to trust the gate.

B. THE FITTING WINDOW IS IMBALANCED. The gate's signal is the mean
   |fitted herd| over a 28-day training window that ends at D-2. If the
   herd only arrived recently, most of that window contains NO herd, so
   the fitted weights are diluted by the herd-free days and BOTH the
   recovered count and the signal under-state what is actually there.
   This is a property of the FIT, not of the threshold.

This script measures both, on a herd that ROLLS IN over time (the
realistic case: customers adopt gradually), at several herd sizes, for
each candidate detector, over a sweep of gate thresholds.

Run: .venv/bin/python scripts/study_11_precision_recall.py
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
from fleetcast.library import build_fleet_library  # noqa: E402
from fleetcast.models import virtual_battery_forecast  # noqa: E402

# the gate's signal uses a 28-day training window ending at D-2
SIG_WINDOW = 28
SIG_LAG = 2


# ------------------------------------------------------------------ helpers
def day_codes(index: pd.DatetimeIndex) -> np.ndarray:
    return pd.factorize(index.tz_convert("Europe/Berlin").normalize())[0]


def signal_from_weights(y, data, lib, W: pd.DataFrame) -> pd.Series:
    """The gate's signal, day by day, from an already-fitted W (no refit)."""
    day = day_codes(y.index)
    A = lib.to_numpy() / 1000.0
    sig = np.full(day.max() + 1, np.nan)
    for d in range(day.max() + 1):
        w = W.iloc[d].to_numpy()
        if np.isnan(w).any():
            continue
        last = d - SIG_LAG
        first = last - SIG_WINDOW
        train = (day > first) & (day <= last)
        if train.any():
            sig[d] = np.abs(A[train] @ w).mean() / data.homes * 1000
    days = pd.Index(y.index).tz_convert("Europe/Berlin").normalize().unique()
    return pd.Series(sig, index=days[:len(sig)])


def window_share(index: pd.DatetimeIndex, share_qh: np.ndarray, day_code: int) -> float:
    """The herd's mean share over the training window the signal saw.

    The window is the SIG_WINDOW days ending at day_code - SIG_LAG.
    """
    codes = day_codes(index)                       # array, one per quarter-hour
    last = day_code - SIG_LAG                      # the last day in the window
    first = last - SIG_WINDOW                      # exclusive
    in_window = (codes > first) & (codes <= last)  # array vs scalars, both ways
    if not in_window.any():
        return float("nan")
    return float(share_qh[in_window].mean())


def precision_at_prevalence(tp: int, fp: int, fn: int, tn: int, base: float,
                            prevalence: float) -> float:
    """Precision the supplier would see if the herd were on `prevalence` of days.

    Precision depends on the base rate, so a precision measured on one
    scenario does not transfer to a portfolio where the herd is rarer. This
    rescales the confusion matrix to a different prevalence, holding the
    detector's BEHAVIOUR fixed: the same share of days is flagged, and the
    same share of the flagged days would be positive if the herd were more
    (or less) common.

    With the detector's behaviour fixed:
      sens          = TP / (TP + FN)              the share of herd days caught
      pred_pos_rate = (TP + FP) / N              the share of ALL days flagged
    At a new prevalence p:
      true positives  = p * sens
      flagged days    = pred_pos_rate            (unchanged behaviour)
      precision       = p * sens / pred_pos_rate
    """
    if base != base or base <= 0 or base >= 1:
        return float("nan")
    if prevalence <= 0 or prevalence >= 1:
        return float("nan")
    n = tp + fp + fn + tn
    if n == 0:
        return float("nan")
    sens = tp / (tp + fn) if (tp + fn) else 0.0
    pred_pos_rate = (tp + fp) / n
    if pred_pos_rate <= 0:
        return float("nan")
    return prevalence * sens / pred_pos_rate


def confusion(sig: pd.Series, positive: pd.Series, thr: float) -> dict:
    """Precision/recall at a threshold, with the base rate stated."""
    ok = sig.notna() & positive.notna()
    s = sig[ok] > thr
    p = positive[ok].astype(bool)
    tp = int((s & p).sum())
    fp = int((s & ~p).sum())
    fn = int((~s & p).sum())
    tn = int((~s & ~p).sum())
    n = tp + fp + fn + tn
    base = (tp + fn) / n if n else float("nan")
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / (tp + fn) if tp + fn else float("nan")
    f1 = 2 * prec * rec / (prec + rec) if prec == prec and rec == rec and (prec + rec) else float("nan")
    return {
        "n": n, "base_rate": base, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "accuracy": (tp + tn) / n if n else float("nan"),
        "always_no_accuracy": 1 - base if base == base else float("nan"),
        "precision": prec, "recall": rec, "f1": f1,
        "specificity": tn / (tn + fp) if tn + fp else float("nan"),
        "youden_j": (rec + (tn / (tn + fp) if tn + fp else 0) - 1),
    }


def main() -> None:
    data = rs.load_real()
    lib_fleet = build_fleet_library(data.price, data.pv_fc)
    lib_settings = imp.build_settings_library(data.price, data.pv_fc)
    idx = data.y_real.index
    day = day_codes(idx)

    print(f"real feeders: {len(data.y_real)} quarter-hours, {data.homes} homes, "
          f"{idx[0].date()} to {idx[-1].date()}")
    print(f"the gate's signal uses a {SIG_WINDOW}-day training window ending at D-{SIG_LAG}\n")

    # ---------------------------------------------------------------- scenarios
    # A herd that ROLLS IN. The realistic case: customers adopt gradually,
    # so the positive class is a MINORITY of the days.
    scenarios = {
        # label: (final herd size, start day, end day)
        "20 devices, rolling in over days 250-400": (20, 250, 400),
        "80 devices, rolling in over days 250-400": (80, 250, 400),
        "371 devices, rolling in over days 250-400": (371, 250, 400),
        "371 devices, sudden arrival on day 365": (371, 365, 365),
        # the REALISTIC rare-event case for a supplier in late 2026: the
        # herd arrived only weeks ago, so most of the history is herd-free.
        "371 devices, arriving late on day 600": (371, 600, 600),
    }

    detectors = {
        "joint VB, fleet library (8)": ("joint", lib_fleet),
        "joint VB + forgetting, fleet library (8)": ("forget", lib_fleet),
        "joint VB, settings library (21)": ("joint", lib_settings),
        "NNLS virtual battery, fleet library (8)": ("nnls", lib_fleet),
    }

    rows = []
    dil_rows = []
    sig_cache = {}
    for label, (n_dev, d0, d1) in scenarios.items():
        share_qh = imp.ramp(idx, d0, d1)
        full = rs.price_layer(data, n_dev) * share_qh
        y = data.y_real + full

        for detname, (kind, lib) in detectors.items():
            t0 = time.time()
            if kind == "joint":
                _, W = rs.joint_forecast(y, data, lib.to_numpy() / 1000.0, nonneg=True)
            elif kind == "forget":
                _, W = imp.joint_forecast_forgetting(y, data, lib.to_numpy() / 1000.0,
                                                    tau_days=21.0)
            else:
                _, W = virtual_battery_forecast(y, lib)
            W.columns = lib.columns
            sig = signal_from_weights(y, data, lib, W)

            # the truth for day D: the herd's share over the window the
            # signal actually saw. Positive = a herd big enough to matter
            # was in that window (a quarter of full size or more).
            truth_series = pd.Series(
                [window_share(idx, share_qh, d) for d in range(len(sig))], index=sig.index)
            truth = truth_series
            sig_cache[(label, detname)] = (sig, truth_series)
            for cut in (0.10, 0.25, 0.50):
                positive = truth >= cut
                for thr in (0.005, 0.01, 0.015, 0.02, 0.03, 0.04):
                    c = confusion(sig, positive, thr)
                    c.update({"scenario": label, "detector": detname, "threshold": thr,
                              "positive_cut": cut})
                    c["precision_at_10pct_prevalence"] = precision_at_prevalence(
                        c["tp"], c["fp"], c["fn"], c["tn"], c["base_rate"], 0.10)
                    c["precision_at_2pct_prevalence"] = precision_at_prevalence(
                        c["tp"], c["fp"], c["fn"], c["tn"], c["base_rate"], 0.02)
                    rows.append(c)

            # the FIT-side dilution: recovered devices vs the herd that was
            # actually present in the training window
            # min_count=1 so a day whose fit never ran stays NaN instead of
            # silently reading as zero devices
            recovered = W.sum(axis=1, min_count=1)
            for d in range(len(recovered)):
                if np.isnan(recovered.iloc[d]):
                    continue
                sh = window_share(idx, share_qh, d)
                if sh != sh:
                    continue
                dil_rows.append({
                    "scenario": label, "detector": detname, "day": sig.index[d],
                    "window_share": sh,
                    "true_devices_in_window": n_dev * sh,
                    "recovered_devices": float(recovered.iloc[d]),
                    "ratio": float(recovered.iloc[d]) / (n_dev * sh) if n_dev * sh > 0.5 else np.nan,
                })
            print(f"  {label:42s} | {detname:38s} {time.time() - t0:5.1f}s")

    res = pd.DataFrame(rows)
    dil = pd.DataFrame(dil_rows)

    # ---------------------------------------------------------------- report
    print("\n" + "=" * 112)
    print("1. WHY ACCURACY IS THE WRONG METRIC")
    print("=" * 112)
    print(f"  {'scenario':42s} {'detector':38s} {'base rate':>10s} {'accuracy':>9s} "
          f"{'always-no acc':>14s}")
    for (scen, det), g in res[res.positive_cut == 0.25].groupby(["scenario", "detector"]):
        r = g.iloc[0]
        print(f"  {scen:42s} {det:38s} {r.base_rate:10.1%} {r.accuracy:9.1%} "
              f"{r.always_no_accuracy:14.1%}")
    print("\n  'always-no accuracy' is what a gate that NEVER detects a herd scores.")
    print("  Wherever it is near the accuracy, the accuracy says nothing.")

    print("\n" + "=" * 112)
    print("2. PRECISION AND RECALL AT THE OPERATING POINT (positive cut 0.25)")
    print("=" * 112)
    print(f"  {'scenario':42s} {'detector':38s} {'thr':>6s} {'prec':>7s} {'rec':>7s} "
          f"{'F1':>7s} {'J':>7s} {'prec@10%':>10s} {'prec@2%':>9s}")
    for scen in scenarios:
        for det in detectors:
            g = res[(res.scenario == scen) & (res.detector == det) & (res.positive_cut == 0.25)]
            if g.empty:
                continue
            for _, r in g.sort_values("threshold").iterrows():
                # precision the supplier would see if the herd were on 10 %
                # of days, and on 2 % of days (a small, slow-adopting herd)
                p10 = precision_at_prevalence(r.tp, r.fp, r.fn, r.tn, r.base_rate, 0.10)
                p02 = precision_at_prevalence(r.tp, r.fp, r.fn, r.tn, r.base_rate, 0.02)
                print(f"  {scen:42s} {det:38s} {r.threshold:6.3f} {r.precision:7.1%} "
                      f"{r.recall:7.1%} {r.f1:7.1%} {r.youden_j:7.3f} {p10:10.1%} {p02:9.1%}")
        print()

    print("=" * 112)
    print("3. RECALL BY HERD SIZE (the minority class, split by how big it is)")
    print("=" * 112)
    print("   the days are bucketed by the herd's share in the training window;")
    print("   recall is the share of the days in that bucket the gate catches")
    print(f"\n   {'scenario':42s} {'detector':38s} {'window share':>13s} {'days':>6s} "
          f"{'recall @0.015':>14s}")
    rec_rows = []
    for scen in scenarios:
        share_qh = imp.ramp(idx, *scenarios[scen][1:])
        for detname in detectors:
            key = (scen, detname)
            sig, truth = sig_cache[key]
            for lo, hi in ((0.0, 0.02), (0.02, 0.10), (0.10, 0.25), (0.25, 0.60), (0.60, 1.01)):
                m = (truth >= lo) & (truth < hi) & sig.notna()
                if m.sum() == 0:
                    continue
                rec = float((sig[m] > 0.015).mean())
                rec_rows.append({"scenario": scen, "detector": detname,
                                 "window_share_lo": lo, "window_share_hi": hi,
                                 "days": int(m.sum()), "recall_at_0.015": rec})
                print(f"   {scen:42s} {detname:38s} {lo:5.2f}-{hi:4.2f} "
                      f"{int(m.sum()):6d} {rec:14.1%}")
        print()

    print("=" * 112)
    print("4. THE FIT-SIDE DILUTION: does the recovered count under-state the herd?")
    print("=" * 112)
    print("   recovered devices / the devices that were really in the training window")
    print(f"\n   {'scenario':42s} {'detector':38s} {'share 0.1-0.3':>14s} {'share 0.3-0.6':>14s} "
          f"{'share 0.6-1':>13s}")
    for scen in scenarios:
        for det in detectors:
            g = dil[(dil.scenario == scen) & (dil.detector == det)]
            if g.empty:
                continue
            cells = []
            for lo, hi in ((0.10, 0.30), (0.30, 0.60), (0.60, 1.01)):
                gg = g[(g.window_share >= lo) & (g.window_share < hi)].ratio
                cells.append(f"{gg.median():14.2f}" if len(gg) else f"{'--':>14s}")
            print(f"   {scen:42s} {det:38s} " + " ".join(cells))
        print()
    print("   A ratio below 1 means the fit recovers FEWER devices than were there:")
    print("   the herd-free days in the training window dilute the weights.")

    out = ROOT / "outputs" / "study_11_precision_recall"
    out.mkdir(parents=True, exist_ok=True)
    res.to_csv(out / "metrics.csv", index=False, float_format="%.6f")
    dil.to_csv(out / "dilution.csv", index=False, float_format="%.6f")
    pd.DataFrame(rec_rows).to_csv(out / "recall_by_size.csv", index=False, float_format="%.6f")
    print(f"\nSaved to outputs/study_11_precision_recall/ (3 files)")


if __name__ == "__main__":
    main()
