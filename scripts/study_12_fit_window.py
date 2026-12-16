"""Step 20 - the FIT is where the imbalance bites: how long should the window be?

Step 19 found that the gate's RECALL collapses on a small herd (20 devices:
56 % with the joint virtual battery) and that the recovered device COUNT is
badly over-claimed when the herd is small (11x the devices actually there).
Both point at the same mechanism: the fit's training window is mostly
herd-free.

The joint virtual battery fits on a 56-day window ending at D-2. If a herd
of 20 devices is present on 10 % of the days in that window, the curves can
be scaled UP to explain those few days at the cost of some error on the
rest - so the count is inflated and the per-day signal is diluted. The
herd_signal that gates the boosting uses a 28-day window, which does not
match the 56-day fit.

This script measures the mechanism directly and tests the obvious remedy:
shorten the fitting window so it holds more herd-days and fewer
herd-free ones. For each window length it reports

  * the DILUTION: recovered devices / devices really in the window;
  * the RECALL of the gate on the days that do have a herd;
  * the PRECISION of the gate.

Run: .venv/bin/python scripts/study_12_fit_window.py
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
from fleetcast.library import build_fleet_library  # noqa: E402

SIG_WINDOW = 28
SIG_LAG = 2
WINDOWS = (56, 28, 14, 7)


def day_codes(index: pd.DatetimeIndex) -> np.ndarray:
    return pd.factorize(index.tz_convert("Europe/Berlin").normalize())[0]


def signal_from_weights(y, data, lib, W) -> pd.Series:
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


def window_share(index, share_qh, day_code) -> float:
    """Mean herd share over the training window the signal for `day_code` saw.

    The window is the SIG_WINDOW days ending at day_code - SIG_LAG.
    """
    codes = day_codes(index)                      # array, one per quarter-hour
    last = day_code - SIG_LAG                     # the last day in the window
    first = last - SIG_WINDOW                     # exclusive
    in_window = (codes > first) & (codes <= last)  # array vs scalars, both ways
    if not in_window.any():
        return float("nan")
    return float(share_qh[in_window].mean())


def main() -> None:
    data = rs.load_real()
    lib = build_fleet_library(data.price, data.pv_fc)
    idx = data.y_real.index

    print("the herd's share in the SIGNAL window (28 days, ending at D-2) is what")
    print("the gate sees; the FIT window is what the weights are estimated from.\n")

    scenarios = {
        "20 devices, rolling in over days 250-400": (20, 250, 400),
        "371 devices, rolling in over days 250-400": (371, 250, 400),
        "371 devices, arriving late on day 600": (371, 600, 600),
    }

    rows = []
    for label, (n_dev, d0, d1) in scenarios.items():
        share_qh = imp.ramp(idx, d0, d1)
        y = data.y_real + rs.price_layer(data, n_dev) * share_qh
        for win in WINDOWS:
            _, W = rs.joint_forecast(y, data, lib.to_numpy() / 1000.0, nonneg=True, window=win)
            W.columns = lib.columns
            sig = signal_from_weights(y, data, lib, W)
            truth = pd.Series([window_share(idx, share_qh, d) for d in range(len(sig))],
                              index=sig.index)
            # min_count=1 so a day whose fit never ran stays NaN instead of
            # silently reading as zero devices
            recovered = W.sum(axis=1, min_count=1)

            for d in range(len(sig)):
                sh = truth.iloc[d]
                rec = recovered.iloc[d]
                if sh != sh or np.isnan(rec):
                    continue
                true_dev = n_dev * sh
                rows.append({
                    "scenario": label, "fit_window_days": win, "day": sig.index[d],
                    "window_share": sh, "true_devices_in_window": true_dev,
                    "recovered_devices": float(rec),
                    "dilution": float(rec) / true_dev if true_dev > 0.5 else np.nan,
                    "signal": sig.iloc[d],
                    "gate_on_0.015": bool(sig.iloc[d] > 0.015),
                    "herd_present": bool(sh >= 0.25),
                })
        print(f"  {label:42s} fitted for windows {WINDOWS}")

    df = pd.DataFrame(rows)

    print("\n" + "=" * 104)
    print("1. THE DILUTION: recovered devices / devices really in the window")
    print("=" * 104)
    print(f"  {'scenario':42s} {'fit window':>11s} {'share 0.02-0.10':>16s} {'0.10-0.30':>12s} "
          f"{'0.30-0.60':>12s} {'0.60-1.01':>12s}")
    for label in scenarios:
        for win in WINDOWS:
            g = df[(df.scenario == label) & (df.fit_window_days == win)]
            cells = []
            for lo, hi in ((0.02, 0.10), (0.10, 0.30), (0.30, 0.60), (0.60, 1.01)):
                gg = g[(g.window_share >= lo) & (g.window_share < hi)].dilution.dropna()
                cells.append(f"{gg.median():16.2f}" if len(gg) else f"{'--':>16s}")
            print(f"  {label:42s} {win:11d} " + " ".join(cells))
        print()

    print("=" * 104)
    print("2. THE GATE ON TOP OF EACH FIT: precision and recall")
    print("=" * 104)
    print(f"  {'scenario':42s} {'fit window':>11s} {'prec':>7s} {'rec':>7s} {'F1':>7s} "
          f"{'J':>7s} {'acc':>7s} {'always-no':>10s}")
    pr_rows = []
    for label in scenarios:
        for win in WINDOWS:
            g = df[(df.scenario == label) & (df.fit_window_days == win)]
            g = g[g.signal.notna()]
            pos = g.herd_present
            pred = g["gate_on_0.015"]
            tp = int((pred & pos).sum())
            fp = int((pred & ~pos).sum())
            fn = int((~pred & pos).sum())
            tn = int((~pred & ~pos).sum())
            n = tp + fp + fn + tn
            prec = tp / (tp + fp) if tp + fp else float("nan")
            rec = tp / (tp + fn) if tp + fn else float("nan")
            f1 = 2 * prec * rec / (prec + rec) if prec == prec and rec == rec and (prec + rec) else float("nan")
            acc = (tp + tn) / n if n else float("nan")
            always = 1 - (tp + fn) / n if n else float("nan")
            spec = tn / (tn + fp) if tn + fp else 0.0
            j = rec + spec - 1
            print(f"  {label:42s} {win:11d} {prec:7.1%} {rec:7.1%} {f1:7.1%} "
                  f"{j:7.3f} {acc:7.1%} {always:10.1%}")
            pr_rows.append({"scenario": label, "fit_window_days": win, "tp": tp, "fp": fp,
                            "fn": fn, "tn": tn, "n": n, "precision": prec, "recall": rec,
                            "f1": f1, "accuracy": acc, "always_no_accuracy": always,
                            "base_rate": (tp + fn) / n if n else float("nan")})
        print()

    out = ROOT / "outputs" / "study_12_fit_window"
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "daily.csv", index=False, float_format="%.6f")
    pd.DataFrame(pr_rows).to_csv(out / "gate_metrics.csv", index=False, float_format="%.6f")
    print(f"Saved to outputs/study_12_fit_window/ (2 files)")


if __name__ == "__main__":
    main()
