"""Step 19 - real meters, real prices, real batteries: the Weave smart-meter data.

The question: in the UK's household meters, is there price-aware charging, and does the
detector find it?

The data (Weave, Centre for AI and Climate + CEIMIA): every GB smart meter, aggregated to
LV feeder, at half-hourly settlement periods, with the number of active meters behind the
feeder and the meter's active import in Wh. The import series is import-only, so a battery
shows up as extra import and a PV house does not subtract from it.

The market: the GB day-ahead price (Ember, hourly) - and note that in the recent GB market
the cheapest hours are the AFTERNOON, not the night (1 Aug 2026: the cheapest hour is
14:00 at 55.6 EUR/MWh, while 20:00 costs 175.9). So every statistic here is defined
against the day's own cheapest hours, not a fixed clock window.

Per feeder and day we accumulate:
  total     the day's import
  night     the import in 23:00-07:00 local (the UK's off-peak EV window)
  cheap6    the import in the day's 6 cheapest hours
  cheap4    the import in the day's 4 cheapest hours
  pricew    the import weighted by the price paid

and from them:
  share6    the share of the day's import in the day's 6 cheapest hours
  share4    the same for 4 hours
  disc      the price discount the feeder achieved: (the day's mean price - the mean price
            it paid) / the day's mean price. A price-steered charger buys in the cheapest
            hours and so earns a large discount; an ordinary household earns none.
  resp      the day-to-day response of share6 to the day's price, with the season removed
            (a seasonal correlation is not a price response - the StoreNet lesson).

The battery population comes from the MCS register in the same bucket: 16,648 GB household
batteries, of which 4,829 are standalone (not co-located with PV) and 11,819 PV-coupled,
median 6.9 kWh usable and 3.68 kW.

Run: .venv/bin/python scripts/study_19_weave_dynamic_tariff.py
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

WEAVE = ROOT / "data" / "external" / "weave"
OUT = ROOT / "outputs" / "study_19_weave_dynamic_tariff"
PRICE = ROOT / "data" / "external" / "ember" / "United Kingdom.csv"
D0 = pd.Timestamp("2020-01-01", tz="Europe/London")


def load_price() -> pd.Series:
    df = pd.read_csv(PRICE)
    ts = pd.to_datetime(df["Datetime (UTC)"], utc=True)
    px = pd.to_numeric(df["Price (EUR/MWhe)"], errors="coerce")
    s = pd.Series(px.to_numpy(), index=ts).sort_index()
    s = s[~s.index.duplicated(keep="last")]
    return s.dropna()


def detrend(s: pd.Series, window: int = 31) -> pd.Series:
    """Remove a centred rolling mean (the season) from a daily series."""
    return s - s.rolling(window, center=True, min_periods=15).mean()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    price = load_price()
    px_h = price.resample("h").mean()
    px_local = px_h.copy()
    px_local.index = px_h.index.tz_convert("Europe/London")
    # the day's mean price, keyed by the SAME local day number the accumulator uses
    day_mean = px_local.groupby(px_local.index.normalize()).mean()
    _ids = (day_mean.index - pd.Timestamp("2020-01-01", tz="Europe/London")).days.to_numpy()
    day_of_id = dict(zip(_ids, day_mean.to_numpy()))

    daily = pd.read_parquet(WEAVE / "daily.parquet")
    feeders = pd.read_csv(WEAVE / "feeders.csv")
    print(f"daily rows: {len(daily):,}  feeders: {len(feeders):,}  days: {daily.day.nunique()}")

    # The accumulator stores day OFFSETS (0..n-1), so the calendar date of each offset
    # is not known a priori. It is DERIVED by matching: the population's mean price paid
    # on a day is a direct measurement of that day's market, so the offset series is
    # correlated against the daily mean price for every candidate start date and the
    # best match wins. That verifies the alignment instead of assuming it.
    day_ids = np.sort(daily.day.unique())
    pop_paid = daily.groupby("day").apply(
        lambda x: x.pricew.sum() / x.total.sum(), include_groups=False)
    starts = pd.date_range("2026-04-01", "2026-07-01", freq="D", tz="Europe/London")
    best = (None, -2.0)
    for start in starts:
        ids = (start - pd.Timestamp("2020-01-01", tz="Europe/London")).days + day_ids
        vals = np.array([day_of_id.get(int(i), np.nan) for i in ids])
        if np.isnan(vals).any():
            continue
        c = float(np.corrcoef(vals, pop_paid.to_numpy())[0, 1])
        if c > best[1]:
            best = (start, c)
    start, corr = best
    print(f"day alignment: the first day is {start.date()} (correlation with the "
          f"population's mean price paid: {corr:.4f})")
    ids = (start - pd.Timestamp("2020-01-01", tz="Europe/London")).days + day_ids
    daily["price"] = daily.day.map(dict(zip(day_ids, [day_of_id.get(int(i), np.nan) for i in ids])))

    daily = daily[(daily.total > 0) & daily.price.notna()]
    daily["share6"] = daily.cheap6 / daily.total
    daily["share4"] = daily.cheap4 / daily.total
    daily["disc"] = (daily.price - daily.pricew / daily.total) / daily.price.abs()

    print("\n=== the population, as it stands ===")
    print(f"  feeders with data: {daily.lv_feeder_unique_id.nunique():,}")
    print(f"  share of the day's import in the day's 6 cheapest hours: "
          f"median {daily.share6.median():.3f}  (chance 6/24 = 0.250)")
    print(f"  price discount: median {daily.disc.median():+.4f}  "
          f"(the day's mean price is the reference)")

    # per feeder
    g = daily.groupby("lv_feeder_unique_id")
    per = pd.DataFrame({
        "days": g.size(),
        "import_kwh_day": g.total.median() / 1000.0,
        "share6_mean": g.share6.mean(),
        "share6_std": g.share6.std(),
        "share4_mean": g.share4.mean(),
        "disc_mean": g.disc.mean(),
        "disc_std": g.disc.std(),
        "disc_max": g.disc.max(),
        "night_share": (g.night.sum() / g.total.sum()),
    })
    per = per.join(feeders.set_index("lv_feeder_unique_id")[
        ["secondary_substation_unique_id", "devices"]])
    per = per[per.days >= 60]

    # The energy response: does the feeder BUY MORE ENERGY on cheap days? A consumer
    # that shifts its load around keeps its daily total; a battery (or an EV that is
    # price-optimised) changes how much it imports. This is the statistic with power in
    # this market, because the GB price LEVEL moves a lot from day to day (27 to 131
    # EUR/MWh in the window) while its SHAPE barely moves.
    sub = daily[daily.lv_feeder_unique_id.isin(per.index)].copy()
    sub["kwh_dt"] = sub.groupby("lv_feeder_unique_id").total.transform(detrend)
    sub["price_dt"] = sub.groupby("lv_feeder_unique_id").price.transform(detrend)
    resp_e = {}
    for f, x in sub.groupby("lv_feeder_unique_id"):
        a, b = x.kwh_dt.to_numpy(), x.price_dt.to_numpy()
        ok = np.isfinite(a) & np.isfinite(b)
        resp_e[f] = float(np.corrcoef(a[ok], b[ok])[0, 1]) if ok.sum() > 20 else np.nan
    per["resp_energy"] = pd.Series(resp_e)

    # The day-to-day response: does the share of the cheapest hours follow the day's
    # price? Computed for the candidates only (it needs the per-day series).
    cand = per.sort_values("disc_mean", ascending=False).head(300).index
    sub = daily[daily.lv_feeder_unique_id.isin(cand)].copy()
    sub["share6_dt"] = sub.groupby("lv_feeder_unique_id").share6.transform(detrend)
    sub["price_dt"] = sub.groupby("lv_feeder_unique_id").price.transform(detrend)
    resp = {}
    for f, x in sub.groupby("lv_feeder_unique_id"):
        a, b = x.share6_dt.to_numpy(), x.price_dt.to_numpy()
        ok = np.isfinite(a) & np.isfinite(b)
        resp[f] = float(np.corrcoef(a[ok], b[ok])[0, 1]) if ok.sum() > 20 else np.nan
    per["resp_price"] = pd.Series(resp)

    print("\n=== the distribution across the feeders ===")
    for col, label in (("share6_mean", "share of the import in the day's 6 cheapest hours"),
                        ("disc_mean", "price discount (the day's mean price = 0)"),
                        ("resp_price", "day-to-day response of the share to the day's price")):
        q = per[col].describe(percentiles=[.01, .1, .5, .9, .99, .999])
        print(f"\n{label}")
        print("   " + "  ".join(f"{k}: {v:+.3f}" for k, v in q.items()))

    print(f"\n=== the day-to-day response of the candidates (share6 vs the day's price) ===")
    r = per["resp_price"].dropna()
    if len(r):
        print("   " + "  ".join(f"{k}: {v:+.3f}" for k, v in r.describe(
            percentiles=[.05, .25, .5, .75, .95]).items()))
    print(f"\n=== the energy response across ALL the feeders ===")
    q = per["resp_energy"].dropna()
    print("   " + "  ".join(f"{k}: {v:+.4f}" for k, v in q.describe(
        percentiles=[.001, .01, .1, .5, .9, .99, .999]).items()))
    print(f"   feeders with a negative response (buy more when cheap): "
          f"{(q < 0).mean()*100:.1f} % of {len(q):,}")
    top = per.sort_values("disc_mean", ascending=False).head(40)
    print("\n=== the 15 feeders with the largest price discount ===")
    print(top[["secondary_substation_unique_id", "devices", "import_kwh_day", "share6_mean",
               "share6_std", "disc_mean", "disc_std", "resp_price"]].round(3).to_string())
    per.sort_values("disc_mean", ascending=False).to_csv(OUT / "per_feeder.csv",
                                                          float_format="%.5f")
    daily.to_parquet(OUT / "daily_stats.parquet", index=False)
    print(f"\nsaved {OUT/'per_feeder.csv'} and {OUT/'daily_stats.parquet'}")


if __name__ == "__main__":
    main()
