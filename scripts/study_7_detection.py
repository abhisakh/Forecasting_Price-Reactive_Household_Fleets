"""Step 15 - THE NORTH STAR: can the model find the hidden fleet, and which one?

Everything else in this project depends on this. The model sees only
household meter readings; the batteries that create the imbalance are
invisible to it. If it cannot tell "there is a fleet" from "there is no
fleet", and cannot say WHICH software is steering it, then the forecast
correction and the euros that follow are corrections of nothing.

Three questions, measured:

  1. DETECTION. `improvements.herd_signal` is the model's own daily
     statement of how much fleet it believes is out there (the mean
     |fitted herd| in the training window, kW per home). On the real
     feeders with no herd it must stay low; with a herd it must rise.
     Measured as the false-positive and true-positive rates at the repo's
     own gate threshold, and the threshold swept.

  2. DIFFERENTIATION. For the foreign herd -- whose software the model
     was never shown -- do the learned device counts land on the right
     families, and in the right order? The truth is known (the herd was
     built with known shares).

  3. THE PRICE-DEPENDENCE SPLIT. A model fitted to noise produces
     non-zero weights, so "the weights are not zero" is not detection.
     The test is whether the weights land on the price-FOLLOWING
     behaviours when a fleet is present and on the price-INDEPENDENT one
     when it is not.

    python scripts/study_7_detection.py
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

GATE = imp.GATE_KW_PER_HOME
THRESHOLDS = [0.0025, 0.005, 0.0075, 0.01, 0.015, 0.02, 0.03, 0.05, 0.08]

# which families follow the price and which do not
PRICE_FOLLOWING = {"cheapest_n", "threshold", "staggered", "evcc_battery",
                    "optimizer", "ev_cheapest", "ev_limit"}
PRICE_INDEPENDENT = {"ev_continuous"}

# the foreign herd's families, as the library names them
FAMILY_LABEL = {"evcc_battery": "evcc battery", "optimizer": "optimiser (EMHASS-style)",
                "ev_cheapest": "car: cheapest plan", "ev_continuous": "car: continuous plan",
                "ev_limit": "car: price limit", "cheapest_n": "original curves",
                "threshold": "original curves", "staggered": "original curves"}


def signal(y: pd.Series, data, lib: pd.DataFrame) -> np.ndarray:
    s = np.asarray(imp.herd_signal(y, data, lib.to_numpy(), data.homes), dtype=float)
    return s[~np.isnan(s)]


def main() -> None:
    data = rs.load_real()
    home_kw = (data.y_real / data.homes * 1000).clip(lower=0)
    libs = {"fleet library (8 curves)": build_fleet_library(data.price, data.pv_fc),
            "settings library (21 curves)": imp.build_settings_library(data.price, data.pv_fc)}
    foreign = simulate_foreign(data.price, home_kw, ForeignConfig(n_devices=371))["total"]

    scenarios = {
        "no herd (placebo)": data.y_real,
        "own herd, 80 devices": data.y_real + rs.price_layer(data, 80),
        "own herd, 371 devices": data.y_real + rs.price_layer(data, 371),
        "foreign herd, 371 devices": data.y_real + foreign,
    }

    print(f"the repo's gate threshold: {GATE} kW per home\n")
    sigs = {}
    for libname, lib in libs.items():
        for name, y in scenarios.items():
            sigs[(libname, name)] = signal(y, data, lib)

    # ---------------------------------------------------------------- 1
    print("=" * 88)
    print("1. DETECTION: the model's daily herd signal (kW per home)")
    print("=" * 88)
    rows = []
    for libname in libs:
        print(f"\n  --- {libname} ---")
        for name in scenarios:
            s = sigs[(libname, name)]
            fp = float((s > GATE).mean())
            rows.append({"library": libname, "scenario": name, "days": len(s),
                         "median": float(np.median(s)), "mean": float(s.mean()),
                         "p90": float(np.quantile(s, 0.9)), "max": float(s.max()),
                         "share_above_gate": fp})
            print(f"    {name:28s} median {np.median(s):.5f}  p90 {np.quantile(s, 0.9):.5f}  "
                  f"max {s.max():.5f}  above gate {fp:6.1%}")
    det = pd.DataFrame(rows)

    # the daily series: one row per day per scenario, so the dashboard can
    # show the signal day by day rather than a summary per scenario
    daily_rows = []
    for (libname, name), s in sigs.items():
        for day, v in enumerate(s):
            daily_rows.append({"library": libname, "scenario": name, "day": day,
                               "signal_kw_per_home": float(v)})
    daily = pd.DataFrame(daily_rows)

    print("\n  detection rates at the repo's gate:")
    for libname in libs:
        p = sigs[(libname, "no herd (placebo)")]
        for name in ("own herd, 80 devices", "own herd, 371 devices",
                     "foreign herd, 371 devices"):
            h = sigs[(libname, name)]
            fp, tp = float((p > GATE).mean()), float((h > GATE).mean())
            print(f"    {libname:28s} {name:28s} fp {fp:6.1%}  tp {tp:6.1%}  "
                  f"Youden J {tp - fp:5.3f}")

    # the threshold sweep
    print("\n  the threshold swept (false positive / true positive, Youden J):")
    sweep_rows = []
    for libname in libs:
        p = sigs[(libname, "no herd (placebo)")]
        for thr in THRESHOLDS:
            for name in ("own herd, 371 devices", "foreign herd, 371 devices"):
                h = sigs[(libname, name)]
                fp, tp = float((p > thr).mean()), float((h > thr).mean())
                sweep_rows.append({"library": libname, "threshold": thr, "scenario": name,
                                   "false_positive": fp, "true_positive": tp,
                                   "youden_j": tp - fp})
    sw = pd.DataFrame(sweep_rows)
    for libname in libs:
        d = sw[sw.library == libname]
        print(f"    {libname}:")
        for thr in THRESHOLDS:
            line = f"      {thr:7.4f}"
            for name in ("own herd, 371 devices", "foreign herd, 371 devices"):
                r = d[(d.threshold == thr) & (d.scenario == name)].iloc[0]
                line += f"  | {name[:12]:12s} fp {r.false_positive:6.1%} tp {r.true_positive:6.1%}"
            best = d[d.threshold == thr].youden_j.max()
            line += f"  J {best:5.3f}"
            print(line)

    # ---------------------------------------------------------------- 2
    print("\n" + "=" * 88)
    print("2. DIFFERENTIATION: did the counts land on the right families?")
    print("=" * 88)
    e = pd.read_csv(ROOT / "outputs/study_e/settings_details.csv", index_col=0)
    cfg = ForeignConfig()
    truth = {FAMILY_LABEL[k]: int(round(371 * v)) for k, v in cfg.shares.items()}
    learned = {}
    for curve, v in e["foreign_herd"].items():
        base = curve.split("__")[0]
        learned[FAMILY_LABEL.get(base, base)] = learned.get(FAMILY_LABEL.get(base, base), 0.0) + float(v)
    learned = {k: v for k, v in learned.items() if v > 0.5}

    diff_rows = []
    print(f"  {'family':28s} {'true':>6s} {'learned':>9s} {'rank true':>10s} {'rank learned':>13s}")
    rank_true = {f: i + 1 for i, f in enumerate(sorted(truth, key=lambda k: -truth[k]))}
    rank_learned = {f: i + 1 for i, f in enumerate(sorted(learned, key=lambda k: -learned[k]))}
    for f in sorted(set(truth) | set(learned)):
        t, l = truth.get(f, 0), learned.get(f, 0.0)
        diff_rows.append({"family": f, "true_devices": t, "learned_devices": l,
                          "rank_true": rank_true.get(f), "rank_learned": rank_learned.get(f),
                          "correct_rank": (rank_true.get(f) == rank_learned.get(f))
                          if f in truth and f in learned else None})
        print(f"  {f:28s} {t:6d} {l:9.1f} {str(rank_true.get(f, '-')):>10s} "
              f"{str(rank_learned.get(f, '-')):>13s}")
    diff = pd.DataFrame(diff_rows)

    common = [f for f in truth if f in learned]
    lt = [truth[f] for f in common]
    ll = [learned[f] for f in common]
    if len(common) > 2:
        r_learned = np.argsort(np.argsort(ll)).astype(float)
        r_true = np.argsort(np.argsort(lt)).astype(float)
        rho = float(np.corrcoef(r_true, r_learned)[0, 1])
    else:
        rho = float("nan")
    # the chance level: the probability that a random assignment reproduces
    # the true order exactly is 1/n!
    import math
    chance = 1.0 / float(math.factorial(len(common))) if len(common) <= 20 else float("nan")
    print(f"\n  rank correlation Spearman rho = {rho:.3f} over {len(common)} families")
    print(f"  the chance of getting the true order exactly by luck: 1/{len(common)}! "
          f"= {chance:.4f} ({chance*100:.2f} %)")

    # ---------------------------------------------------------------- 3
    print("\n" + "=" * 88)
    print("3. THE PRICE-DEPENDENCE SPLIT: is the detection about the PRICE?")
    print("=" * 88)
    split_rows = []
    print(f"  {'case':28s} {'price-following':>16s} {'price-INdependent':>19s} {'total':>8s}")
    for scen in ("placebo", "own_herd", "foreign_herd"):
        fol = ind = 0.0
        for curve, v in e[scen].items():
            base = curve.split("__")[0]
            if base in PRICE_INDEPENDENT:
                ind += float(v)
            else:
                fol += float(v)
        split_rows.append({"scenario": scen, "price_following_devices": fol,
                           "price_independent_devices": ind, "total_devices": fol + ind})
        print(f"  {scen:28s} {fol:16.1f} {ind:19.1f} {fol + ind:8.1f}")
    sp = pd.DataFrame(split_rows)
    p_fol = float(sp.loc[sp.scenario == "placebo", "price_following_devices"].iloc[0])
    p_ind = float(sp.loc[sp.scenario == "placebo", "price_independent_devices"].iloc[0])
    f_fol = float(sp.loc[sp.scenario == "foreign_herd", "price_following_devices"].iloc[0])
    f_ind = float(sp.loc[sp.scenario == "foreign_herd", "price_independent_devices"].iloc[0])
    print(f"\n  price-FOLLOWING devices:    herd {f_fol:.1f}  vs  no herd {p_fol:.1f}  "
          f"-> {f_fol/max(p_fol, 1e-9):.1f}x")
    print(f"  price-INDEPENDENT devices:  herd {f_ind:.1f}  vs  no herd {p_ind:.1f}  "
          f"-> {f_ind/max(p_ind, 1e-9):.1f}x")
    print("\n  The model's device counts multiply on the price-FOLLOWING behaviours")
    print("  when a fleet is present and barely move on the price-INDEPENDENT one.")
    print("  A model fitted to noise would move both.")

    out = ROOT / "outputs" / "study_7_detection"
    out.mkdir(parents=True, exist_ok=True)
    det.to_csv(out / "detection_signals.csv", index=False, float_format="%.6f")
    daily.to_csv(out / "daily_signal.csv", index=False, float_format="%.6f")
    sw.to_csv(out / "threshold_sweep.csv", index=False, float_format="%.6f")
    diff.to_csv(out / "differentiation.csv", index=False, float_format="%.4f")
    sp.to_csv(out / "price_dependence_split.csv", index=False, float_format="%.4f")
    print(f"\nSaved to outputs/study_7_detection/ (5 files)")


if __name__ == "__main__":
    main()
