"""Pull the half-hourly series for named feeders out of the Weave months.

Run: .venv/bin/python scripts/fetch_weave.py --series SSEN-123456789001 SSEN-...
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
COLS = ["lv_feeder_unique_id", "secondary_substation_unique_id",
        "aggregated_device_count_active", "total_consumption_active_import",
        "data_collection_log_timestamp"]


class HttpFile(io.RawIOBase):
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
        self.pos = off if whence == io.SEEK_SET else (
            self.pos + off if whence == io.SEEK_CUR else self._size + off)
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", nargs="+", default=["2026-06", "2026-07", "2026-08"])
    ap.add_argument("--series", nargs="+", required=True)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    want = set(args.series)
    frames = []
    for month in args.months:
        pf = pq.ParquetFile(HttpFile(f"{BASE}/{month}.parquet"))
        t0 = time.time()
        for g in range(pf.metadata.num_row_groups):
            df = pf.read_row_group(g, columns=COLS).to_pandas()
            hit = df[df.lv_feeder_unique_id.isin(want)]
            if not hit.empty:
                frames.append(hit)
        print(f"  {month}: {time.time()-t0:.0f}s", flush=True)
    out = pd.concat(frames, ignore_index=True)
    out = out.drop_duplicates(subset=["lv_feeder_unique_id", "data_collection_log_timestamp"])
    out = out.sort_values(["lv_feeder_unique_id", "data_collection_log_timestamp"])
    path = OUT / "series.csv"
    if path.exists():          # merge with what is already there, do not overwrite
        old = pd.read_csv(path)
        old["data_collection_log_timestamp"] = pd.to_datetime(
            old["data_collection_log_timestamp"], utc=True)
        out = (pd.concat([old, out], ignore_index=True)
                 .drop_duplicates(subset=["lv_feeder_unique_id", "data_collection_log_timestamp"])
                 .sort_values(["lv_feeder_unique_id", "data_collection_log_timestamp"]))
    out.to_csv(path, index=False)
    print(f"saved {path}: {len(out):,} rows, {out.lv_feeder_unique_id.nunique()} feeders, "
          f"{out.data_collection_log_timestamp.min()} .. {out.data_collection_log_timestamp.max()}")


if __name__ == "__main__":
    main()
