"""Fetch the Weave smart-meter data and scan it for price-aware charging.

The data (Weave, Centre for AI and Climate + CEIMIA) is the UK's smart meter data at
LV-feeder level: one row per (LV feeder, settlement period), with the number of active
meters behind the feeder and the meter's active import in Wh for that half hour. It is
publicly readable from S3 as monthly parquet files.

Why this data: it is the only open dataset that covers the recent era - the 15-minute
market era (Oct 2025) and the first years of dynamic retail tariffs - with real meters at
national scale. 92,544 LV feeders with 2.2 million meters in the SSEN region alone.

WHAT WE LOOK FOR, and why it is the right test. A battery that steers on the price does
not charge in the same hours every night; it charges in the day's cheapest hours, so its
charging MOVES with the day's price. That is measurable from the meter alone:
  * the share of a feeder's night-time import that lands in the day's cheapest 6 hours
    (chance = 25 %): a price-steered device scores high, and - the point - its score
    CHANGES from day to day, while a device on a fixed night window does not.
    (The intersection matters: the day's cheapest hours are usually at night, so the
    day's-cheapest-6h import on its own is not the statistic - it is the night import
    that lands IN those hours that counts.);
  * the mean price paid by the night-time import against the day's mean price;
  * the day-to-day response of both, with the season removed (a seasonal correlation is
    not a price response - the StoreNet lesson).

The import series is import-only (no export is recorded), so a battery shows up as extra
night-time import and a PV house does not subtract from it.

Run: .venv/bin/python scripts/fetch_weave.py --months 2026-06 2026-07 2026-08
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import argparse
import io
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "external" / "weave"
BASE = "https://s3.eu-west-2.amazonaws.com/weave.energy/smart-meter"
PRICE = ROOT / "data" / "external" / "ember" / "United Kingdom.csv"

COLS = ["lv_feeder_unique_id", "secondary_substation_unique_id",
        "aggregated_device_count_active", "total_consumption_active_import",
        "data_collection_log_timestamp"]
NIGHT_HOURS = list(range(23, 24)) + list(range(0, 7))
D0 = pd.Timestamp("2020-01-01", tz="Europe/London")


class HttpFile(io.RawIOBase):
    """A seekable, readable file object over HTTP range requests."""

    def __init__(self, url: str):
        self.url = url
        self.pos = 0
        self.session = requests.Session()
        head = self.session.head(url, timeout=60)
        head.raise_for_status()
        self._size = int(head.headers["Content-Length"])

    @property
    def size(self) -> int:
        return self._size

    def seekable(self):
        return True

    def readable(self):
        return True

    def seek(self, off, whence=io.SEEK_SET):
        if whence == io.SEEK_SET:
            self.pos = off
        elif whence == io.SEEK_CUR:
            self.pos += off
        else:
            self.pos = self._size + off
        return self.pos

    def tell(self):
        return self.pos

    def read(self, n=-1):
        if n is None or n < 0:
            n = self._size - self.pos
        if n <= 0:
            return b""
        end = min(self.pos + n - 1, self._size - 1)
        r = self.session.get(self.url, headers={"Range": f"bytes={self.pos}-{end}"}, timeout=300)
        r.raise_for_status()
        data = r.content
        self.pos += len(data)
        return data


def load_price() -> pd.Series:
    df = pd.read_csv(PRICE)
    ts = pd.to_datetime(df["Datetime (UTC)"], utc=True)
    px = pd.to_numeric(df["Price (EUR/MWhe)"], errors="coerce")
    s = pd.Series(px.to_numpy(), index=ts).sort_index()
    s = s[~s.index.duplicated(keep="last")]
    return s.dropna()


class Accumulator:
    """Per (day, feeder) sums of the four statistics we need."""

    def __init__(self):
        self.feeders: list[str] = []
        self.subs: list[str] = []
        self.devices: list[int] = []
        self.index: dict[str, int] = {}
        self.day0: int | None = None
        self.blocks: dict[str, np.ndarray] = {}

    def _grow(self, ndays: int, nfeeders: int) -> None:
        for k, v in self.blocks.items():
            if v.shape[0] < ndays or v.shape[1] < nfeeders:
                new = np.zeros((max(ndays, v.shape[0]), max(nfeeders, v.shape[1])))
                new[:v.shape[0], :v.shape[1]] = v
                self.blocks[k] = new

    def add_rows(self, df: pd.DataFrame, price_h: pd.Series,
                 cheapest_by_day: dict[int, list[int]]) -> None:
        """cheapest_by_day is keyed by the LOCAL day number (days since 2020-01-01)."""
        ts = pd.DatetimeIndex(df["data_collection_log_timestamp"])
        local = ts.tz_convert("Europe/London")
        hours = (local - pd.Timedelta(minutes=30)).hour.to_numpy()
        days = (local.normalize() - D0).days.to_numpy()
        keys = df["lv_feeder_unique_id"].to_numpy()
        unknown = set(keys) - set(self.index)
        for k in unknown:
            self.index[k] = len(self.feeders)
            self.feeders.append(k)
            self.subs.append("")
            self.devices.append(0)
        rows = np.fromiter((self.index[k] for k in keys), dtype=np.int64, count=len(keys))
        if self.day0 is None:
            self.day0 = int(days.min())
        ndays = int(days.max()) - self.day0 + 1
        if not self.blocks:
            for name in ("total", "night", "cheap6", "cheap4", "pricew"):
                self.blocks[name] = np.zeros((ndays, len(self.feeders)))
        self._grow(ndays, len(self.feeders))
        wh = df["total_consumption_active_import"].to_numpy().astype(np.float64)
        p = price_h.reindex((ts - pd.Timedelta(minutes=30)).floor("h")).to_numpy()
        night = np.isin(hours, NIGHT_HOURS)
        cheap = np.zeros(len(hours), dtype=bool)
        cheap4 = np.zeros(len(hours), dtype=bool)
        for d in np.unique(days):
            ch = cheapest_by_day.get(int(d))
            if ch:
                m = days == d
                cheap[m] = np.isin(hours[m], list(ch))
                cheap4[m] = np.isin(hours[m], list(ch)[:4])
        flat = (days - self.day0).astype(np.int64) * len(self.feeders) + rows
        n = ndays * len(self.feeders)
        for name, w in (("total", wh), ("night", wh * night), ("cheap6", wh * cheap),
                        ("cheap4", wh * cheap4), ("pricew", wh * p)):
            np.add.at(self.blocks[name].reshape(-1), flat, w)

    def meta_frame(self) -> pd.DataFrame:
        return pd.DataFrame({"lv_feeder_unique_id": self.feeders,
                             "secondary_substation_unique_id": self.subs,
                             "devices": self.devices})

    def daily_frame(self) -> pd.DataFrame:
        ndays = self.blocks["total"].shape[0]
        return pd.DataFrame({
            "day": np.repeat(np.arange(ndays), len(self.feeders)),
            "lv_feeder_unique_id": np.tile(self.feeders, ndays),
            **{k: v.reshape(-1) for k, v in self.blocks.items()},
        })


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", nargs="+", default=["2026-06", "2026-07", "2026-08"])
    ap.add_argument("--max-groups", type=int, default=0,
                    help="read only this many row groups per month (a smoke test)")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    price = load_price()
    px_h = price.resample("h").mean()
    # the day's cheapest hours are decided in LOCAL time (the settlement period's own
    # local hour), so the price series is put on a local index for this step
    px_local = px_h.copy()
    px_local.index = px_h.index.tz_convert("Europe/London")
    cheapest = {}
    for d in px_local.index.normalize().unique():
        vals = px_local[px_local.index.normalize() == d].dropna()
        if len(vals) >= 20:
            # ORDERED by price, so the first 4 are the day's 4 cheapest hours
            cheapest[int((d - pd.Timestamp("2020-01-01", tz="Europe/London")).days)] = list(
                vals.nsmallest(6).index.hour)
    print(f"price: {price.index.min()} .. {price.index.max()} ({len(price):,} hours)", flush=True)

    acc = Accumulator()
    for month in args.months:
        pf = pq.ParquetFile(HttpFile(f"{BASE}/{month}.parquet"))
        t0 = time.time()
        ng = pf.metadata.num_row_groups if not args.max_groups else min(args.max_groups,
                                                                         pf.metadata.num_row_groups)
        for g in range(ng):
            df = pf.read_row_group(g, columns=COLS).to_pandas()
            if df.empty:
                continue
            df = df.drop_duplicates(subset=["lv_feeder_unique_id", "data_collection_log_timestamp"])
            acc.add_rows(df, px_h, cheapest)
            if g == 0:
                first = df.drop_duplicates("lv_feeder_unique_id").set_index("lv_feeder_unique_id")
                for f, i in acc.index.items():
                    if f in first.index:
                        acc.subs[i] = first.loc[f, "secondary_substation_unique_id"]
                        dv = first.loc[f, "aggregated_device_count_active"]
                        dv = 0 if pd.isna(dv) else float(dv)
                        acc.devices[i] = int(dv)
        print(f"  {month}: {len(acc.feeders):,} feeders, {time.time()-t0:.0f}s", flush=True)

    acc.meta_frame().to_csv(OUT / "feeders.csv", index=False)
    acc.daily_frame().to_parquet(OUT / "daily.parquet", index=False)
    print(f"saved {OUT/'feeders.csv'} and {OUT/'daily.parquet'}: "
          f"{len(acc.feeders):,} feeders, {acc.blocks['total'].shape[0]} days")


if __name__ == "__main__":
    main()
