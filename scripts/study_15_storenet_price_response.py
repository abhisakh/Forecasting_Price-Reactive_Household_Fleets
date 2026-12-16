"""Step 24 - on REAL households: do the batteries follow the price, and which ones?

StoreNet (Dingle, Ireland, 2020): 20 households, each with a 3.3 kW / 10 kWh sonnen battery
and a smart meter on a day/night tariff; 10 of them also have 2.4 kW of rooftop PV. Measured
per minute: consumption, PV production, battery CHARGE, battery DISCHARGE and state of charge.

This step derives the label set the project needs, from measurement rather than from any
published field:

  L1  battery present          all 20 (sonnen 3.3 kW / 10 kWh)          - published
  L2  PV                       10 of 20 have PV, 10 do not             - measured
  L3  PV battery vs normal     grid-charged share of all charging      - measured
  L3b price-aware?             does the charging follow the wholesale price - measured

The wholesale price is the SEM day-ahead (SEMOpx, via Ember's European hourly price file):
8,784 hourly values for 2020, minimum -41.09 EUR/MWh, 382 negative-price hours, and a clear
night valley (03:00-06:00 at 8-13 EUR/MWh) against an evening peak (17:00-19:00 at 33-36).

Run: .venv/bin/python scripts/study_15_storenet_price_response.py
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

ST = ROOT / "data" / "external" / "storenet"
EMBER = ROOT / "data" / "external" / "ember"
OUT = ROOT / "outputs" / "study_15_storenet_price_response"
DUBLIN = ZoneInfo("Europe/Dublin")


def load_price() -> pd.Series:
    df = pd.read_csv(EMBER / "Ireland.csv")
    ts = pd.to_datetime(df["Datetime (UTC)"], utc=True)
    px = pd.to_numeric(df["Price (EUR/MWhe)"], errors="coerce")
    s = pd.Series(px.to_numpy(), index=ts).sort_index()
    return s[~s.index.duplicated(keep="last")]


def main() -> None:
    price = load_price()
    OUT.mkdir(parents=True, exist_ok=True)
    price.to_csv(OUT / "ie_price_hourly.csv", header=["price_eur_mwh"])
    print(f"price: {len(price)} hours, {price.index.min()} -> {price.index.max()}, "
          f"min {price.min():.2f}, max {price.max():.2f}, "
          f"{int((price < 0).sum())} negative hours")

    rows = []
    for h in range(1, 21):
        f = ST / f"H{h}_W.csv"
        if not f.exists():
            continue
        # the exported headers carry a leading space, so read everything and
        # strip the names afterwards rather than guessing at usecols
        df = pd.read_csv(f)
        df.columns = [c.strip() for c in df.columns]
        # the export carries Irish LOCAL time; the two DST-clash hours a year
        # are dropped rather than guessed at
        ts = pd.to_datetime(df["date"]).dt.tz_localize(
            DUBLIN, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
        df["date"] = ts
        df = df.set_index("date").sort_index()
        hourly = df.resample("1h").mean()
        hourly = hourly.join(price.rename("price"), how="left")
        ch = hourly["Charge(W)"]
        dis = hourly["Discharge(W)"]
        prod = hourly["Production(W)"]
        cons = hourly["Consumption(W)"]
        # the grid series, from the measured flows
        hourly["grid_import"] = cons + ch - prod - dis
        day = hourly.index.floor("D")
        g = hourly.groupby(day)
        pv_kwh = g["Production(W)"].mean().sum() / 1000.0
        ch_kwh = g["Charge(W)"].mean().sum() / 1000.0
        dis_kwh = g["Discharge(W)"].mean().sum() / 1000.0
        imp_kwh = g["grid_import"].mean().sum() / 1000.0
        # grid-charged share: charging not covered by the PV surplus
        surplus = (prod - cons).clip(lower=0)
        grid_charge = (ch - surplus).clip(lower=0)
        gc_kwh = float(grid_charge.groupby(day).mean().sum() / 1000.0)
        # the price response: within each day, does the charging sit in the cheap hours?
        daily_corr, cheap_share = [], []
        for d, sub in hourly.groupby(day):
            c = sub["Charge(W)"].to_numpy()
            p = sub["price"].to_numpy()
            ok = ~np.isnan(c) & ~np.isnan(p)
            if ok.sum() < 12 or c[ok].sum() <= 0 or np.std(p[ok]) < 1e-9:
                continue
            daily_corr.append(float(np.corrcoef(c[ok], p[ok])[0, 1]))
            order = np.argsort(p[ok])
            k = max(1, int(round(0.25 * ok.sum())))
            cheap_share.append(float(c[ok][order[:k]].sum() / c[ok].sum()))
        night = (hourly.index.hour >= 22) | (hourly.index.hour < 6)
        # the time-convention check: peak PV must land near 13:00 UTC
        pv_hour = (hourly.groupby(hourly.index.hour)["Production(W)"].mean()
                   .idxmax() if pv_kwh > 0.05 else np.nan)
        rows.append({
            "pv_peak_hour_utc": pv_hour,
            "house": h,
            "has_pv": pv_kwh > 0.05,
            "pv_kWh_day": pv_kwh / 365,
            "charge_kWh_day": ch_kwh / 365,
            "discharge_kWh_day": dis_kwh / 365,
            "grid_import_kWh_day": imp_kwh / 365,
            "grid_charge_kWh_day": gc_kwh / 365,
            "grid_charge_share_pct": 100 * gc_kwh / max(ch_kwh, 1e-9),
            "price_corr_charge": float(np.mean(daily_corr)) if daily_corr else np.nan,
            "share_charge_in_cheapest_quarter": float(np.mean(cheap_share)) if cheap_share else np.nan,
            "charge_at_night_pct": 100 * float((ch[night].fillna(0) > 0).mean()),
            "n_days_priced": len(daily_corr),
        })
        print(f"  house {h} done", flush=True)

    r = pd.DataFrame(rows)
    r.to_csv(OUT / "households.csv", index=False, float_format="%.4f")
    pd.set_option("display.width", 220)
    print()
    print("=== the 20 StoreNet households, 2020 ===")
    print(r.round(2).to_string(index=False))
    print()
    for lab, g in (("PV households", r[r.has_pv]), ("NO-PV households", r[~r.has_pv])):
        if g.empty:
            continue
        print(f"  {lab:16s} n={len(g)}  grid-charged share {g.grid_charge_share_pct.median():5.1f} %  "
              f"corr(charging, price) {g.price_corr_charge.median():+.3f}  "
              f"share of charging in the cheapest quarter of the day "
              f"{g.share_charge_in_cheapest_quarter.median():.1%}  "
              f"charging at night {g.charge_at_night_pct.median():.1f} %")
    print(f"\nSaved to outputs/study_15_storenet_price_response/ (2 files)")


if __name__ == "__main__":
    main()
