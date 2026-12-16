"""Step 30 - the population timing test: does ANY Weave feeder follow the price?

The question Step 29 could not answer at the tail's edge: the 40 feeders with the largest
price discount showed no price-following, but 40 is small. So this step runs the same test
on 300 of the population's largest price discount and on 300 randomly drawn feeders of the
same population (the null), on the half-hourly series.

The statistic: for each feeder-day, the charging block is the feeder's import MINUS its own
baseline for that hour (the median over the window), so it is isolated from ordinary load;
its centroid is the excess-weighted mean hour of that block - WHERE the block sits. Against
the market: the day's 4 cheapest hours and their centroid - WHEN the cheap window is. The
timing correlation over the days says whether the block MOVES with the market.

A fixed-window charger does not move with it (correlation ~0 or negative: the market's window
slides off it). A price-follower's block moves with it (correlation positive and large).

Run: .venv/bin/python scripts/study_30_population_timing.py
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

from fleetcast.data import daily_cheapest_hours  # noqa: E402

OUT = ROOT / "outputs" / "study_30_population_timing"
WEAVE = ROOT / "data" / "external" / "weave"
PRICE = ROOT / "data" / "external" / "ember" / "United Kingdom.csv"
N_TAIL = 300
N_NULL = 300
SEED = 20261215


def market_days(px: pd.Series) -> tuple[dict, dict]:
    """The day's 4 cheapest hours, and their centroid."""
    w0 = px[(px.index >= "2024-10-01") & (px.index < "2025-01-01")]
    cheap = daily_cheapest_hours(w0, n_hours=4, tz="Europe/London")
    return cheap, {day: float(np.mean(list(h))) for day, h in cheap.items()}


def load_price() -> pd.Series:
    df = pd.read_csv(PRICE)
    ts = pd.to_datetime(df["Datetime (UTC)"], utc=True)
    px = pd.to_numeric(df["Price (EUR/MWhe)"], errors="coerce")
    s = pd.Series(px.to_numpy(), index=ts).sort_index()
    return s[~s.index.duplicated(keep="last")].dropna()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    px = load_price()
    cheap4, cent4 = market_days(px)
    print(f"the market: {len(cent4)} days; the cheap window's centroid moves "
          f"{np.std(list(cent4.values())):.2f} h (std)")

    # ---- the feeders: the population's per-feeder statistics (the daily aggregates)
    daily = pd.read_parquet(WEAVE / "daily.parquet")
    feeders = pd.read_csv(WEAVE / "feeders.csv").set_index("lv_feeder_unique_id")
    g = daily.groupby("lv_feeder_unique_id")
    per = pd.DataFrame({
        "days": g.size(),
        "night_kwh_day": g.night.median() / 1000.0,
        "total_kwh_day": g.total.median() / 1000.0,
    })
    per["night_share"] = per.night_kwh_day / per.total_kwh_day
    per = per[per.days >= 60].join(feeders[["secondary_substation_unique_id", "devices"]])
    # the price discount is filled in below, once the day's mean price is known
    print(f"the population with 60+ days: {len(per):,}")

    # the price discount needs the day's mean price, which the accumulator does not carry:
    # it is derived from the data (the population's mean price paid against the calendar's
    # daily mean price, over every candidate start date - the best match wins)
    offsets = np.sort(daily.day.unique())
    dm = px.groupby(px.index.normalize()).mean()
    dm_off = (dm.index - pd.Timestamp("2020-01-01", tz="Europe/London")).days.to_numpy()
    dm_by_off = dict(zip(dm_off, dm.to_numpy()))
    paid = daily.groupby("day").apply(lambda x: x.pricew.sum() / x.total.sum(), include_groups=False)
    best = (None, -2.0)
    for start in pd.date_range("2024-09-15", "2024-12-15", freq="D"):
        base = (start.tz_localize("Europe/London")
                - pd.Timestamp("2020-01-01", tz="Europe/London")).days
        vals = np.array([dm_by_off.get(base + int(o), np.nan) for o in offsets])
        p = paid.to_numpy()
        ok = np.isfinite(vals) & np.isfinite(p)
        if ok.sum() < 30:
            continue
        c = float(np.corrcoef(vals[ok], p[ok])[0, 1])
        if c > best[1]:
            best = (start, c)
    start, corr = best
    base = (start.tz_localize("Europe/London")
            - pd.Timestamp("2020-01-01", tz="Europe/London")).days
    print(f"the day alignment: the first day is {start.date()} (correlation {corr:.4f})")
    day_price = {int(o): dm_by_off.get(base + int(o), np.nan) for o in offsets}
    dd = daily.copy()
    dd["price"] = dd.day.map(day_price)
    # a day with no import has no price paid: it must not enter the discount
    dd = dd[dd.price.notna() & (dd.total > 0)]
    per["disc_mean"] = dd.groupby("lv_feeder_unique_id").apply(
        lambda x: ((x.price - x.pricew / x.total) / x.price.abs()).mean(), include_groups=False)
    per["night_share"] = (dd.groupby("lv_feeder_unique_id").night.sum()
                          / dd.groupby("lv_feeder_unique_id").total.sum())
    per = per[per.days >= 60]

    # ---- the half-hourly series: which feeders do we actually have it for?
    series = pd.read_csv(WEAVE / "series.csv")
    series["ts"] = pd.to_datetime(series.data_collection_log_timestamp, utc=True)
    series = series[(series.ts >= "2024-10-01") & (series.ts < "2025-01-01")].copy()
    # the uint32-overflow markers are not physical readings
    series = series[series.total_consumption_active_import <= 1e7]
    available = set(series.lv_feeder_unique_id.unique())
    per = per[per.index.isin(available)]

    # ---- the samples: the tail (the largest price discount) and the null (random),
    # both drawn from the feeders we have the half-hourly series for
    tail = per.sort_values("disc_mean", ascending=False).head(N_TAIL)
    rng = np.random.default_rng(SEED)
    pool = per.drop(index=tail.index)
    null = pool.iloc[rng.choice(len(pool), size=min(N_NULL, len(pool)), replace=False)]
    assert not (set(null.index) & set(tail.index)), "the null and the tail must not overlap"
    print(f"  the available feeders: {len(per):,}; the tail's discount "
          f"{tail.disc_mean.min():+.3f} to {tail.disc_mean.max():+.3f}; the null's "
          f"{null.disc_mean.min():+.3f} to {null.disc_mean.max():+.3f}")
    print(f"the tail: {len(tail)} feeders, the discount {tail.disc_mean.min():+.3f} to "
          f"{tail.disc_mean.max():+.3f}, the night share median {tail.night_share.median():.3f}")
    print(f"the null: {len(null)} feeders, the discount {null.disc_mean.min():+.3f} to "
          f"{null.disc_mean.max():+.3f}, the night share median {null.night_share.median():.3f}")

    # ---- the half-hourly series, cut to the samples
    series["local"] = series.ts.dt.tz_convert("Europe/London").dt.tz_localize(None)
    series["hour"] = series.local.dt.hour
    series["day"] = series.local.dt.normalize()
    series["kwh"] = series.total_consumption_active_import / 1000.0
    wanted = set(tail.index) | set(null.index)
    series = series[series.lv_feeder_unique_id.isin(wanted)]
    print(f"the series: {len(series):,} rows for {series.lv_feeder_unique_id.nunique()} feeders "
          f"(the tail {len(set(tail.index) & set(series.lv_feeder_unique_id))}, the null "
          f"{len(set(null.index) & set(series.lv_feeder_unique_id))})")

    rows = []
    for fid, sub in series.groupby("lv_feeder_unique_id"):
        mat = sub.pivot_table(index="day", columns="hour", values="kwh",
                              aggfunc="sum").reindex(columns=range(24))
        mat = mat.reindex([d for d in cheap4 if d in mat.index]).fillna(0.0)
        if len(mat) < 60:
            continue
        excess = mat - mat.median()                 # the block, isolated from ordinary load
        mass = excess.clip(lower=0).sum(axis=1)
        centroid = (excess.clip(lower=0) * np.arange(24)).sum(axis=1) / mass.replace(0, np.nan)
        c4 = pd.Series({d: cent4[d] for d in mat.index})
        ok = centroid.notna() & c4.notna()
        if ok.sum() < 40:
            continue
        rows.append({
            "feeder": fid,
            "group": "tail" if fid in set(tail.index) else "ordinary",
            "days": int(ok.sum()),
            "block_kwh_day": float(mass.median()),
            "centroid_median": float(centroid.median()),
            "centroid_std": float(centroid.std()),
            "timing_corr": float(np.corrcoef(centroid[ok], c4[ok])[0, 1]),
            "disc_mean": float(per.loc[fid, "disc_mean"]),
            "night_share": float(per.loc[fid, "night_share"]),
            "devices": int(per.loc[fid, "devices"]),
        })
    r = pd.DataFrame(rows)
    r.to_csv(OUT / "timing.csv", index=False, float_format="%.5f")

    print("\n=== the timing correlation: the tail against the ordinary feeders ===")
    for g2, sub in r.groupby("group"):
        c = sub.timing_corr
        print(f"  {g2:5s} n={len(sub):4d}  the timing correlation: median {c.median():+.3f}  "
              f"10 % {c.quantile(.1):+.3f}  90 % {c.quantile(.9):+.3f}  max {c.max():+.3f}")
        print(f"        the block {sub.block_kwh_day.median():.1f} kWh/day  "
              f"the night share {sub.night_share.median():.3f}  "
              f"the price discount {sub.disc_mean.median():+.3f}")
    t = r[r.group == "tail"]
    n = r[r.group == "null"]
    thr = float(n.timing_corr.quantile(0.99))
    print(f"\n  the tail's timing correlation above the null's 99th percentile ({thr:+.3f}): "
          f"{int((t.timing_corr > thr).sum())} of {len(t)}")
    print(f"  the tail's above +0.30: {int((t.timing_corr > 0.30).sum())} of {len(t)}   "
          f"the null's above +0.30: {int((n.timing_corr > 0.30).sum())} of {len(n)}")
    print("\n  the 12 tail feeders with the strongest price-following signature:")
    print(t.nlargest(12, "timing_corr")[["feeder", "devices", "disc_mean", "night_share",
                                         "block_kwh_day", "centroid_median",
                                         "timing_corr"]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
