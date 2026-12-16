"""Trend test: does the sunny-vs-cloudy evening gap in the grid imbalance grow with home batteries?

Solar home batteries charge from their own panels on sunny days and cover the household's
evening use; on cloudy days they are nearly empty. If this is not in suppliers' forecasts, the
grid should be longer on sunny evenings than on cloudy ones, and the gap should grow with
installed home-battery capacity (2019 -> 2026). No smart software is needed for this effect.

Per year: NRV-Saldo minus the part explained by day-ahead load and solar forecast errors,
minus that year's hour x month average. Days are sunny (solar energy >= 1.2 x the month's
median for that year) or cloudy (<= 0.8 x). Evening = 17:00-21:00 German time.
Gap = cloudy - sunny (MW); positive = grid shorter on cloudy evenings.

    python scripts/solar_battery_trend.py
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
from fleetcast.data import load_rebap  # noqa: E402

RAW = ROOT / "data" / "raw"
# approximate home-battery capacity in each year (GWh), from BSW-Solar / Battery Charts figures
HOME_GWH = {2019: 1.7, 2020: 2.3, 2021: 3.5, 2022: 5.5, 2023: 9.5, 2024: 13.5, 2025: 17.5, 2026: 21.0}


def load_smard() -> pd.DataFrame:
    parts = []
    for name in ("smard_solar_load_2019_2025.csv", "smard_forecast_vs_actual_15min.csv"):
        f = pd.read_csv(RAW / name)
        f.index = pd.DatetimeIndex(pd.to_datetime(f.pop("utc_start"), utc=True))
        parts.append(f[["load_act", "load_fc", "pv_act", "pv_fc"]] * 4)  # MWh/QH -> MW
    s = pd.concat(parts)
    return s[~s.index.duplicated(keep="last")].sort_index()


def gap_stats(d: pd.DataFrame) -> dict:
    ev = d[(d.hour >= 17) & (d.hour < 21) & d.weather.isin(["sunny", "cloudy"])]
    day = ev.groupby(["weather", "day"]).res.mean()
    c, s = day.loc["cloudy"], day.loc["sunny"]
    gap = c.mean() - s.mean()
    ci = 1.96 * np.sqrt(c.var() / len(c) + s.var() / len(s))
    return {"gap_mw": gap, "ci95": ci, "cloudy_days": len(c), "sunny_days": len(s)}


def main() -> None:
    smard = load_smard()
    nrv = load_rebap(RAW / "nrv_saldo_2019_2026.csv", value_col="Deutschland").rename("nrv")
    nrv = nrv[~nrv.index.duplicated()]
    d = pd.concat([smard, nrv], axis=1, join="inner").dropna()
    d = d[d.index < pd.Timestamp("2026-10-01", tz="Europe/Berlin").tz_convert("UTC")]
    loc = d.index.tz_convert("Europe/Berlin")
    d["year"], d["month"], d["hour"], d["day"] = loc.year, loc.month, loc.hour, loc.date
    d["e_load"] = d.load_act - d.load_fc
    d["e_pv"] = d.pv_fc - d.pv_act

    rows = []
    for y, g in d.groupby("year"):
        g = g.copy()
        A = np.column_stack([g.e_load, g.e_pv, np.ones(len(g))])
        coef, *_ = np.linalg.lstsq(A, g.nrv, rcond=None)
        g["res"] = g.nrv - A @ coef
        g["res"] -= g.groupby(["month", "hour"]).res.transform("mean")
        pv_day = g.groupby("day").pv_act.sum()
        mon = pd.Series(pd.to_datetime(pv_day.index).month, index=pv_day.index)
        rel = pv_day / pv_day.groupby(mon).transform("median")
        g["weather"] = g.day.map(lambda x: "sunny" if rel[x] >= 1.2 else ("cloudy" if rel[x] <= 0.8 else "mixed"))
        all_ = gap_stats(g)
        summer = gap_stats(g[g.month.isin([5, 6, 7, 8])])
        rows.append({"year": y, "home_battery_gwh": HOME_GWH.get(y),
                     "gap_mw": all_["gap_mw"], "ci95": all_["ci95"],
                     "summer_gap_mw": summer["gap_mw"], "summer_ci95": summer["ci95"],
                     "days_cloudy": all_["cloudy_days"], "days_sunny": all_["sunny_days"]})
    res = pd.DataFrame(rows)
    print(res.round(1).to_string(index=False))
    r = np.corrcoef(res.home_battery_gwh, res.gap_mw)[0, 1]
    slope = np.polyfit(res.home_battery_gwh, res.gap_mw, 1)[0]
    print(f"\nUnweighted: r = {r:.2f}; slope = {slope:.1f} MW per GWh (no standard error)")
    for col, ci in (("gap_mw", "ci95"), ("summer_gap_mw", "summer_ci95")):
        # weighted least squares, weights = 1 / variance of each yearly gap
        w = 1 / (res[ci] / 1.96) ** 2
        X = np.column_stack([np.ones(len(res)), res.home_battery_gwh])
        cov = np.linalg.inv(X.T @ (X * w.to_numpy()[:, None]))
        b = cov @ X.T @ (w * res[col])
        print(f"Weighted ({col}): slope = {b[1]:.1f} MW per GWh, 95% CI ± {1.96 * np.sqrt(cov[1, 1]):.1f}")
    res.to_csv(ROOT / "outputs" / "solar_battery_trend.csv", index=False)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ink, quiet, accent, grey = "#1f1f1f", "#6b6b6b", "#2b6cb0", "#9a9a9a"
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.axhline(0, color=grey, lw=0.8)
    ax.errorbar(res.year - 0.08, res.gap_mw, yerr=res.ci95, fmt="o", color=accent, ms=7, capsize=3, label="All months")
    ax.errorbar(res.year + 0.08, res.summer_gap_mw, yerr=res.summer_ci95, fmt="s", color=grey, ms=6, capsize=3, label="Summer only (May–Aug)")
    for _, row in res.iterrows():
        ax.text(row.year, ax.get_ylim()[0] if False else -0, "", fontsize=1)
    ax2 = ax.twiny()
    ax2.set_xlim(ax.get_xlim()); ax2.set_xticks(res.year)
    ax2.set_xticklabels([f"{v:g} GWh" for v in res.home_battery_gwh], fontsize=8, color=quiet)
    ax2.set_xlabel("Approx. home-battery capacity", fontsize=8.5, color=quiet)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax.set_ylabel("Cloudy minus sunny evening imbalance (MW)", color=quiet)
    ax.set_xticks(res.year)
    ax.legend(frameon=False, fontsize=8.5, loc="upper left")
    for x, lab in ((2020.4, "Tibber DE"), (2022.3, "Heartbeat AI"), (2025.0, "§41a tariffs")):
        ax.axvline(x, color="#d9d9d9", lw=0.8, ls="--", zorder=0)
        ax.text(x + 0.05, ax.get_ylim()[1] * 0.92, lab, fontsize=7.5, color=quiet)
    fig.suptitle("Evening grid imbalance: cloudy minus sunny days, by year (95% CI)", x=0.01, ha="left", fontsize=11, color=ink)
    fig.text(0.01, 0.01, "Data: netztransparenz NRV-Saldo, SMARD load and solar forecasts/actuals. 2026 = Jan–Sep. Battery GWh approximate.", fontsize=7.5, color=quiet)
    fig.tight_layout(rect=(0, 0.04, 1, 0.93))
    fig.savefig(ROOT / "outputs" / "solar_battery_trend.png", dpi=160)
    print("Saved outputs/solar_battery_trend.csv and .png")


if __name__ == "__main__":
    main()
