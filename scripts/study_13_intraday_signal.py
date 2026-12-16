"""Step 21 - does a DAILY aggregate throw away the charging and discharging?

The user's objection to the detection figure: "you wrote one data point per
day, but the hourly data was available; taking one per day misses the
charging and discharging of a price-aware battery".

Part of it is right, and it is about the PRICE, not the load:
  * the household LOAD is quarter-hourly for the whole window (2023-03 to
    2025-03), 96 points a day;
  * the day-ahead PRICE for that window is HOURLY, held constant across
    the four quarter-hours (one distinct value per hour). Genuinely
    15-minute prices only exist from 2025-09-30;
  * the FIT is on quarter-hours: 70,176 rows, 288 quarter-hour calendar
    slots x 3 day types. So the weights ARE identified from the intra-day
    shape.

What IS daily is the GATE STATISTIC:
    herd_signal(D) = mean over the 28-day training window of |A . w|
i.e. a MAGNITUDE. It deliberately discards WHEN the fleet trades, and
because it is a mean of absolute values it cannot tell a herd that is
present every day from one present on a quarter of the days.

This script asks whether a statistic that keeps the timing does better.
Three per day:

  A  MAGNITUDE (what the repo uses now)
       mean over the training window of |A . w|, kW per home.

  B  PRICE-FOLLOWING SPREAD (keeps the intra-day timing)
       for each day in the window: mean(A . w) in the day's 4 CHEAPEST
       hours minus mean(A . w) in the day's 4 DEAREST hours, then the
       median over the window. A price-aware fleet IMPORTS when the price
       is low and EXPORTS when it is high, so this is strongly positive
       for a price-following herd and ~0 for a clock-driven one.

  C  WITHIN-DAY PRICE CORRELATION
       corr(A . w, price) within each day, median over the window. Same
       information as B, but scale-free.

B and C are SIGNED and averaged over hundreds of quarter-hours, so the
fitting noise CANCELS. A is an absolute value averaged, so noise ADDS.
That is the prediction: B and C should separate better than A.

Scenarios include a herd that trades on only a quarter of the days (a
fleet with a price limit only acts on volatile days), which is where a
magnitude statistic should be weakest, and a PASSIVE herd (a fixed
charging clock, no price response), which is where a magnitude statistic
should be WRONG (it sees a fleet) and a timing statistic should be right
(it says: not price-driven).

Run: .venv/bin/python scripts/study_13_intraday_signal.py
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

from fleetcast import realstudy as rs  # noqa: E402
from fleetcast.foreign import ForeignConfig, simulate_foreign  # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402

SIG_WINDOW = 28
SIG_LAG = 2
CHEAP_HOURS = 4
DAYS_IN_WINDOW = 28


def day_codes(index: pd.DatetimeIndex) -> np.ndarray:
    return pd.factorize(index.tz_convert("Europe/Berlin").normalize())[0]


def daily_stats(y, data, lib, W) -> pd.DataFrame:
    """Per signal day: the magnitude (A), the price-following spread (B) and
    the within-day price correlation (C).

    A and B are in kW per HOME (A is kW per device and w is a device
    count, so A . w is kW in total and is divided by the number of homes).
    """
    """Per signal day: the magnitude (A), the price-following spread (B) and
    the within-day price correlation (C)."""
    day = day_codes(y.index)
    A = lib.to_numpy()                      # kW per device, per quarter-hour
    price = data.price.to_numpy()
    days = pd.Index(y.index).tz_convert("Europe/Berlin").normalize().unique()
    out = {"day": days, "A_magnitude": np.full(len(days), np.nan),
           "B_price_spread": np.full(len(days), np.nan),
           "C_price_corr": np.full(len(days), np.nan),
           "A_daily_median": np.full(len(days), np.nan)}
    n_days = len(days)
    for d in range(n_days):
        w = W.iloc[d].to_numpy()
        if np.isnan(w).any():
            continue
        last = d - SIG_LAG
        first = last - SIG_WINDOW
        if first < 0:
            continue
        rows = np.where((day > first) & (day <= last))[0]
        if rows.size == 0:
            continue
        fitted = (A[rows] @ w) / data.homes        # kW per home, per quarter-hour
        pr = price[rows]
        out["A_magnitude"][d] = np.abs(fitted).mean()

        # per-day spread and correlation over the window's days
        spreads, corrs, dailies = [], [], []
        for dd in np.unique(day[rows]):
            m = day[rows] == dd
            h = fitted[m]
            p = pr[m]
            if h.size < 8 or np.std(h) < 1e-9 or np.std(p) < 1e-9:
                continue
            order = np.argsort(p)
            cheap = h[order[:CHEAP_HOURS]].mean()
            dear = h[order[-CHEAP_HOURS:]].mean()
            spreads.append(cheap - dear)
            corrs.append(float(np.corrcoef(h, p)[0, 1]))
            dailies.append(float(np.abs(h).mean()))
        if spreads:
            out["B_price_spread"][d] = float(np.median(spreads))
            out["C_price_corr"][d] = float(np.median(corrs))
            out["A_daily_median"][d] = float(np.median(dailies))
    return pd.DataFrame(out).set_index("day")


def separation(stats: pd.DataFrame, column: str) -> tuple[float, float, float]:
    """(placebo max, herd min, ratio) for one statistic."""
    p = stats.loc[stats.scenario == "no herd (placebo)", column].dropna()
    h = stats.loc[stats.scenario != "no herd (placebo)", column].dropna()
    if p.empty or h.empty:
        return float("nan"), float("nan"), float("nan")
    return float(p.max()), float(h.min()), float(h.min() / p.max()) if p.max() else float("nan")


def best_threshold(all_stats: pd.DataFrame, scenario: str, column: str) -> dict:
    """Precision/recall of the best threshold for one statistic.

    `all_stats` must be the WHOLE table: the placebo rows are the negatives.
    """
    p = all_stats.loc[all_stats.scenario == "no herd (placebo)", column].dropna()
    h = all_stats.loc[all_stats.scenario == scenario, column].dropna()
    if p.empty or h.empty:
        return {}
    vals = np.unique(np.concatenate([p.values, h.values]))
    cands = np.unique(np.concatenate([[vals.min() - 1e-6], (vals[:-1] + vals[1:]) / 2, [vals.max() + 1e-6]]))
    best = {}
    for thr in cands:
        if column == "B_price_spread":
            # a large spread means a herd; a small one means the placebo
            tp = int((h > thr).sum()); fp = int((p > thr).sum())
            fn = int((h <= thr).sum()); tn = int((p <= thr).sum())
        elif column == "C_price_corr":
            # a price-following herd correlates NEGATIVELY with the price
            tp = int((h < thr).sum()); fp = int((p < thr).sum())
            fn = int((h >= thr).sum()); tn = int((p >= thr).sum())
        else:
            tp = int((h > thr).sum()); fp = int((p > thr).sum())
            fn = int((h <= thr).sum()); tn = int((p <= thr).sum())
        n = tp + fp + fn + tn
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        j = prec + (tn / (tn + fp) if tn + fp else 0) - 1
        if j > best.get("youden_j", -9):
            best = {"threshold": float(thr), "precision": prec, "recall": rec,
                    "youden_j": j, "false_positive": fp / (fp + tn) if (fp + tn) else 0.0,
                    "tp": tp, "fp": fp, "fn": fn, "tn": tn}
    return best


def main() -> None:
    data = rs.load_real()
    lib = build_fleet_library(data.price, data.pv_fc)
    idx = data.y_real.index
    day = day_codes(idx)

    print("the household LOAD is quarter-hourly for the whole window;")
    print("the day-ahead PRICE for 2023-25 is hourly (1 value per hour);")
    print("the FIT is on quarter-hours; the DAILY point is only the gate statistic.\n")

    # a herd that trades on only a quarter of the days: a fleet with a price
    # limit only acts when the day's price spread is wide
    spread_by_day = data.price.groupby(data.price.index.normalize()).agg(lambda x: x.max() - x.min())
    busy_days = set(spread_by_day[spread_by_day >= spread_by_day.quantile(0.75)].index.normalize())
    trade_mask = np.isin(idx.normalize(), list(busy_days))

    home_kw = (data.y_real / data.homes * 1000).clip(lower=0)
    passive = simulate_foreign(data.price, home_kw,
                               ForeignConfig(n_devices=371, shares={"ev_continuous": 1.0}, seed=11))["total"]

    scenarios = {
        "no herd (placebo)": data.y_real,
        "own herd, 80 devices": data.y_real + rs.price_layer(data, 80),
        "own herd, 371 devices": data.y_real + rs.price_layer(data, 371),
        "foreign herd, 371 devices": data.y_real + simulate_foreign(
            data.price, home_kw, ForeignConfig(n_devices=371))["total"],
        "passive herd, 371 devices (a clock, no price)": data.y_real + passive,
        "own herd on 1 day in 4 (a price limit)":
            data.y_real + rs.price_layer(data, 371) * trade_mask,
    }

    frames = []
    for label, y in scenarios.items():
        _, W = rs.joint_forecast(y, data, lib.to_numpy() / 1000.0, nonneg=True)
        W.columns = lib.columns
        s = daily_stats(y, data, lib, W)
        s["scenario"] = label
        frames.append(s.reset_index())
        print(f"  fitted {label}")
    stats = pd.concat(frames, ignore_index=True)

    print("\n" + "=" * 100)
    print("1. SEPARATION: the placebo's worst day against the herd's best day")
    print("=" * 100)
    print(f"  {'scenario':44s} {'A magnitude':>26s} {'B price spread':>26s} {'C price corr':>26s}")
    for label in scenarios:
        s = stats[stats.scenario == label]
        row = f"  {label:44s}"
        for col in ("A_magnitude", "B_price_spread", "C_price_corr"):
            v = s[col].dropna()
            if v.empty:
                row += f" {'--':>26s}"
            elif label == "no herd (placebo)":
                row += f" {'max ' + format(v.max(), '.4f'):>26s}"
            else:
                row += f" {'min ' + format(v.min(), '.4f'):>26s}"
        print(row)
    print()
    print("  A price-aware herd: the magnitude is high, the spread is POSITIVE (it imports")
    print("  when the price is low), the correlation is NEGATIVE.")
    print("  A passive herd: the magnitude is high, the spread is ~0, the correlation is ~0.")

    print("\n" + "=" * 100)
    print("2. DOES THE TIMING STATISTIC SEPARATE BETTER? (herd vs placebo)")
    print("=" * 100)
    for label in scenarios:
        if label == "no herd (placebo)":
            continue
        s = stats[stats.scenario == label]
        p = stats[stats.scenario == "no herd (placebo)"]
        print(f"\n  {label}")
        for col in ("A_magnitude", "B_price_spread", "C_price_corr"):
            pv = p[col].dropna()
            hv = s[col].dropna()
            if pv.empty or hv.empty:
                continue
            if col == "A_magnitude":
                gap = hv.min() - pv.max()
                verdict = "SEPARATED" if gap > 0 else "overlap"
            elif col == "B_price_spread":
                gap = hv.min() - pv.max()
                verdict = "SEPARATED" if gap > 0 else "overlap"
            else:
                gap = pv.min() - hv.max()
                verdict = "SEPARATED" if gap > 0 else "overlap"
            print(f"    {col:16s} placebo [{pv.min():+.4f}, {pv.max():+.4f}]  "
                  f"herd [{hv.min():+.4f}, {hv.max():+.4f}]  -> {verdict}")

    print("\n" + "=" * 100)
    print("3. THE BEST THRESHOLD ON EACH STATISTIC (Youden J)")
    print("=" * 100)
    rows = []
    for label in scenarios:
        if label == "no herd (placebo)":
            continue
        s = stats[stats.scenario == label]
        for col in ("A_magnitude", "B_price_spread", "C_price_corr"):
            b = best_threshold(stats, label, col)
            if not b:
                continue
            rows.append({"scenario": label, "statistic": col, **b})
            print(f"  {label:44s} {col:16s} thr {b['threshold']:+.4f}  "
                  f"prec {b['precision']:6.1%}  rec {b['recall']:6.1%}  J {b['youden_j']:6.3f}")
    print()
    print("  NOTE: the best threshold is fitted on this data, so it is an upper bound.")
    print("  What is comparable across the rows is the Youden J.")

    out = ROOT / "outputs" / "study_13_intraday_signal"
    out.mkdir(parents=True, exist_ok=True)
    stats.to_csv(out / "daily_statistics.csv", index=False, float_format="%.6f")
    pd.DataFrame(rows).to_csv(out / "best_thresholds.csv", index=False, float_format="%.6f")
    print(f"\nSaved to outputs/study_13_intraday_signal/ (2 files)")


if __name__ == "__main__":
    main()
