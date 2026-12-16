"""Step 20a - pick the real portfolios out of the 2024 whole-GB Weave data.

A portfolio is one secondary substation (its LV feeders together), the same unit as the
German study's 26 feeders. For the false-alarm rate we want a random sample of real
substations, spread over the DNOs, with enough meters to be a residential portfolio.

The injection test uses one bigger portfolio.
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
OUT = ROOT / "outputs" / "study_20_weave_detector"
N_PORTFOLIOS = 240
MIN_METERS = 15
SEED = 20261214


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    daily = pd.read_parquet(WEAVE / "daily.parquet")
    feeders = pd.read_csv(WEAVE / "feeders.csv")
    daily = daily.merge(feeders[["lv_feeder_unique_id", "secondary_substation_unique_id",
                                 "devices"]], on="lv_feeder_unique_id")
    g = daily.groupby("secondary_substation_unique_id").agg(
        feeders=("lv_feeder_unique_id", "nunique"), meters=("devices", "max"),
        days=("day", "nunique"), imp=("total", "sum"), pricew=("pricew", "sum"),
        night=("night", "sum"), cheap6=("cheap6", "sum"))
    g = g[(g.days >= 80) & (g.meters >= MIN_METERS) & (g.feeders >= 2)]
    g["dno"] = g.index.str.split("-").str[0]
    print(f"candidate portfolios: {len(g):,} substations, "
          f"{g.dno.nunique()} DNOs, meters {g.meters.median():.0f} (median)")

    rng = np.random.default_rng(SEED)
    # a random sample, but with at least a few from every DSO so the sample is national
    picked = []
    for dno, grp in g.groupby("dno"):
        take = min(len(grp), max(2, N_PORTFOLIOS // g.dno.nunique() // 3))
        idx = rng.choice(len(grp), size=take, replace=False)
        picked.extend(grp.iloc[idx].index.tolist())
    picked = list(dict.fromkeys(picked))
    # and the injection portfolio: the largest one available
    inj = g.sort_values("meters", ascending=False).index[0]
    if inj not in picked:
        picked.append(inj)
    picked = list(dict.fromkeys(picked))
    sel = g.loc[picked].copy()
    sel["role"] = np.where(sel.index == inj, "injection", "sample")

    rows = []
    for sub in sel.index:
        fs = feeders[feeders.secondary_substation_unique_id == sub].lv_feeder_unique_id.tolist()
        rows.append({"secondary_substation_unique_id": sub, "role": sel.loc[sub, "role"],
                     "feeders": sel.loc[sub, "feeders"], "meters": int(sel.loc[sub, "meters"]),
                     "dno": sel.loc[sub, "dno"],
                     "lv_feeder_unique_id": " ".join(fs)})
    port = pd.DataFrame(rows)
    port.to_csv(OUT / "portfolios.csv", index=False)
    print(f"\nselected {len(port)} portfolios: {len(port[port.role=='sample'])} for the "
          f"false-alarm rate, 1 for the injection")
    print(port.groupby("role").agg(n=("meters", "size"), meters_median=("meters", "median"),
                                   meters_total=("meters", "sum")).to_string())
    print("\nby DNO:")
    print(port.groupby("dno").agg(n=("meters", "size"), meters=("meters", "sum")).to_string())

    all_feeders = sorted({f for s in port.lv_feeder_unique_id for f in s.split(" ")})
    (OUT / "feeders.txt").write_text(" ".join(all_feeders))
    print(f"\nfeeders to pull: {len(all_feeders)}")


if __name__ == "__main__":
    main()
