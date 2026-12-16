"""Step 26 - THE MODEL ON REAL HOUSEHOLDS: can it find the batteries and tell the
PV ones from the price-following ones?

This is the north star on real data, with no simulated herd anywhere.

The data: the StoreNet community (Dingle, Ireland, 2020). 20 households, each with a
3.3 kW / 10 kWh sonnen battery and a smart meter on a day/night tariff; 10 of them also
with 2.4 kW of rooftop PV. Measured every minute: consumption, PV production, battery
charge, battery discharge and state of charge (Step 24).

The two arms, which is what makes this test clean:
  A  the grid series AS MEASURED - the batteries are in there;
  B  the SAME grid series with the battery removed (consumption - PV production).
     Same households, same weather, same price, one measured component taken out.
     The difference between the arms is exactly the batteries' contribution: no overlay,
     no simulation, no assumption.

The truth (all measured in Step 24):
  20 batteries in total - 10 in the PV households (grid-charged share 35-74 %) and
  10 in the no-PV households (grid-charged share 100 %, and price-following: a -0.202
  correlation with the wholesale price and 47.5 % of the charging in the day's cheapest
  quarter against 25 % by chance).

What the model is given: the grid series only, the SEM day-ahead price, the PV and the
temperature. The battery channel, the consumption channel and the state of charge are NOT
given - the point is to see whether the meter alone carries the answer.

Caveats stated up front:
  * the PV passed to the normal forecast is the MEASURED PV, so the normal forecast is
    optimistic about tomorrow's solar. That makes the residual smaller and the test
    HARDER, so a detection here is a conservative result.
  * the price is hourly (Ember's file averages the SEM's 30-minute prices) and is held
    across the quarter-hours, as in the German 2023-25 data.
  * the PV feature is normalised by the market's own PV peak (pv_scale_mw), because that
    normaliser is a market constant and 60,000 MW is Germany's.

Run: .venv/bin/python scripts/study_16_storenet_model.py [--per-house]
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fleetcast import improvements as imp  # noqa: E402
from fleetcast import realstudy as rs  # noqa: E402
from fleetcast.library import build_fleet_library, build_pv_battery_fleet  # noqa: E402

ST = ROOT / "data" / "external" / "storenet"
EMBER = ROOT / "data" / "external" / "ember"
OUT = ROOT / "outputs" / "study_16_storenet_model"
DUBLIN = ZoneInfo("Europe/Dublin")
RESAMPLE = "15min"
PRICE_COLS = ("cheapest_n", "threshold", "staggered", "batt_fleet", "optimizer_fleet",
               "ev_cheapest_fleet", "ev_continuous_fleet", "ev_limit_fleet")


def load_price() -> pd.Series:
    df = pd.read_csv(EMBER / "Ireland.csv")
    ts = pd.to_datetime(df["Datetime (UTC)"], utc=True)
    px = pd.to_numeric(df["Price (EUR/MWhe)"], errors="coerce")
    s = pd.Series(px.to_numpy(), index=ts).sort_index()
    return s[~s.index.duplicated(keep="last")]


def load_temperature() -> pd.Series:
    w = pd.read_csv(ST / "weather.csv")
    w.columns = [c.strip() for c in w.columns]
    ts = pd.to_datetime(w["date"], format="%d/%m/%Y %H:%M", utc=True)
    t = pd.to_numeric(w["drybulb"], errors="coerce")
    s = pd.Series(t.to_numpy(), index=ts).sort_index()
    return s[~s.index.duplicated(keep="last")]


def load_households() -> tuple[pd.DataFrame, dict]:
    """15-minute series per household: consumption, PV, charge, discharge."""
    frames = {}
    for h in range(1, 21):
        f = ST / f"H{h}_W.csv"
        if not f.exists():
            continue
        df = pd.read_csv(f)
        df.columns = [c.strip() for c in df.columns]
        ts = pd.to_datetime(df["date"]).dt.tz_localize(
            DUBLIN, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
        df["date"] = ts
        df = df.set_index("date").sort_index()
        cols = {}
        for src, dst in (("Consumption(W)", "cons"), ("Production(W)", "pv"),
                         ("Charge(W)", "ch"), ("Discharge(W)", "dis")):
            cols[dst] = pd.to_numeric(df[src], errors="coerce")
        frames[h] = pd.DataFrame(cols).resample(RESAMPLE).mean()
    # the households' index sets differ (the two DST-clash hours a year are
    # dropped per household), so align them on their union
    common = sorted(set().union(*[set(f.index) for f in frames.values()]))
    frames = {h: f.reindex(pd.DatetimeIndex(common)) for h, f in frames.items()}
    # flat columns "<house>_<flow>"; pandas refuses a dict of frames keyed by int
    flat = {}
    for h, f in frames.items():
        for c in f.columns:
            flat[f"{h}_{c}"] = f[c]
    per = pd.DataFrame(flat)
    meta = {}
    for h in frames:
        has_pv = frames[h]["pv"].max() > 50.0
        meta[h] = {"pv_kwp": 2.4 if has_pv else 0.0,
                   "house_kwh": frames[h]["cons"].sum() / 1000.0 * 365.0,
                   "has_pv": has_pv}
    return per, meta


def build_library(price, pv_mw, meta, households):
    """The library for this market: the fleet library plus the PV-coupled battery
    family, built from the households that HAVE PV (so the family means 'a battery
    whose roof fills it')."""
    lib = build_fleet_library(price, pv_mw)
    with_pv = [h for h in households if meta[h]["has_pv"]]
    kwp = np.array([meta[h]["pv_kwp"] for h in with_pv])
    kwh = np.array([meta[h]["house_kwh"] for h in with_pv])
    installed_mw = kwp.sum() / 1000.0
    profile = (pv_mw.to_numpy() / installed_mw) if installed_mw else pv_mw.to_numpy() * 0
    lib["pv_batt_fleet"] = build_pv_battery_fleet(
        price, pv_mw, kwp, kwh, pv_per_kwp=profile)
    return lib


def fit_arm(y, data, lib, homes):
    """Fit the joint virtual battery and return the weights and the daily signal."""
    lib_y = lib.reindex(y.index).fillna(0.0)
    curves_kw = lib_y.to_numpy()
    _, W = rs.joint_forecast(y, data, curves_kw / 1000.0, nonneg=True)
    W.columns = lib.columns
    sig = imp.herd_signal(y, data, curves_kw, homes, W=W)
    return W, sig


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    price_h = load_price()
    temp_h = load_temperature()
    per, meta = load_households()
    idx = per.index
    households = sorted({int(c.split("_")[0]) for c in per.columns})
    homes = len(households)
    print(f"data: {len(idx)} quarter-hours, {idx.min()} -> {idx.max()}, {homes} households")

    def total(flow: str) -> pd.Series:
        cols = [f"{h}_{flow}" for h in households]
        return per[cols].sum(axis=1)

    cons, pv, ch, dis = total("cons"), total("pv"), total("ch"), total("dis")
    # the StoreNet columns are WATTS, so MW is /1e6
    grid_with = (cons + ch - pv - dis) / 1e6
    grid_without = (cons - pv) / 1e6
    price = price_h.reindex(idx, method="ffill")
    temp = temp_h.reindex(idx, method="ffill")
    pv_mw = (pv / 1e6).clip(lower=0)
    pv_peak = float(pv_mw.max())

    lib = build_library(price, pv_mw, meta, households)
    print(f"library: {list(lib.columns)}")
    print(f"portfolio: PV peak {pv_peak * 1000:.1f} kW, mean load {float(cons.mean()):.1f} W, "
          f"mean grid with batteries {float(grid_with.mean()) * 1000:.2f} W, "
          f"without {float(grid_without.mean()) * 1000:.2f} W")

    data = rs.RealData(
        y_real=grid_with, homes=homes, price=price, pv_fc=pv_mw, temp=temp,
        responses=pd.DataFrame(index=idx),
        # the 20 sonnen batteries are 3.3 kW each (the README of the dataset)
        battery_kw_mean=3.3 * homes, filled_share=1.0,
        gap_report={}, pv_scale_mw=pv_peak, tz="Europe/Dublin")

    arms = {"A: batteries present": grid_with, "B: batteries removed": grid_without}
    rows, signals = [], {}
    for label, y in arms.items():
        print(f"\nfitting arm {label} ...", flush=True)
        W, sig = fit_arm(y, data, lib, homes)
        v = W.iloc[rs.WARMUP_DAYS:]
        med = {c: float(v[c].median()) for c in lib.columns}
        rows.append({"arm": label, **med, "claimed_total": float(sum(med.values()))})
        signals[label] = sig
        print(f"  claimed devices per family (median): "
              + ", ".join(f"{c} {med[c]:.1f}" for c in lib.columns))

    claims = pd.DataFrame(rows).set_index("arm")
    claims.to_csv(OUT / "claims.csv", float_format="%.3f")

    # the daily signal and the threshold, taken from the placebo arm
    sA, sB = signals["A: batteries present"], signals["B: batteries removed"]
    thr = float(np.nanmax(sB))
    print(f"\n=== the daily signal (kW per home) ===")
    print(f"  arm A (batteries present): median {np.nanmedian(sA):.5f}  max {np.nanmax(sA):.5f}")
    print(f"  arm B (batteries removed): median {np.nanmedian(sB):.5f}  max {np.nanmax(sB):.5f}")
    print(f"  threshold from the placebo arm: {thr:.5f}")
    print(f"  arm A days above it: {100 * float((sA > thr).mean()):.1f} %")
    print(f"  arm B days above it: {100 * float((sB > thr).mean()):.1f} %")

    pd.DataFrame({"arm_A": np.asarray(sA), "arm_B": np.asarray(sB)}).to_csv(
        OUT / "daily_signal.csv", index=False, float_format="%.6f")

    # per household
    if "--per-house" in sys.argv:
        print("\n=== per household ===")
        rows = []
        for h in households:
            c, p_, c_h, d_h = (per[f"{h}_cons"], per[f"{h}_pv"],
                               per[f"{h}_ch"], per[f"{h}_dis"])
            keep = c.notna() & p_.notna() & c_h.notna() & d_h.notna()
            c, p_, c_h, d_h = c[keep], p_[keep], c_h[keep], d_h[keep]
            gA = (c + c_h - p_ - d_h) / 1e6
            gB = (c - p_) / 1e6
            hprice, htemp = price.reindex(gA.index), temp.reindex(gA.index)
            hpv = (p_ / 1e6).clip(lower=0)
            d1 = rs.RealData(y_real=gA, homes=1, price=hprice, pv_fc=hpv,
                             temp=htemp, responses=pd.DataFrame(index=gA.index),
                             battery_kw_mean=3.3, filled_share=1.0, gap_report={},
                             pv_scale_mw=max(float(hpv.max()), 1e-6), tz="Europe/Dublin")
            d2 = rs.RealData(y_real=gB, homes=1, price=hprice, pv_fc=hpv,
                             temp=htemp, responses=pd.DataFrame(index=gA.index),
                             battery_kw_mean=3.3, filled_share=1.0, gap_report={},
                             pv_scale_mw=max(float(hpv.max()), 1e-6), tz="Europe/Dublin")
            WA, _ = fit_arm(gA, d1, lib, 1)
            WB, _ = fit_arm(gB, d2, lib, 1)
            va = WA.iloc[rs.WARMUP_DAYS:]
            vb = WB.iloc[rs.WARMUP_DAYS:]
            rows.append({
                "house": h, "has_pv": meta[h]["has_pv"],
                **{f"A_{c_}": float(va[c_].median()) for c_ in lib.columns},
                **{f"B_{c_}": float(vb[c_].median()) for c_ in lib.columns},
                "A_total": float(sum(va[c_].median() for c_ in lib.columns)),
                "B_total": float(sum(vb[c_].median() for c_ in lib.columns)),
            })
            print(f"  house {h}: A {rows[-1]['A_total']:.1f} devices, B {rows[-1]['B_total']:.1f}")
        ph = pd.DataFrame(rows)
        ph.to_csv(OUT / "per_household.csv", index=False, float_format="%.3f")
        print(ph.round(2).to_string(index=False))

    print(f"\nSaved to outputs/study_16_storenet_model/")


if __name__ == "__main__":
    main()
