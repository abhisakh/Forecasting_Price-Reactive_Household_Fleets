"""Pick FeederBW low-voltage feeders for Study C (real aggregate household load).

Source: FeederBW (Netze BW + KIT), Zenodo record 19550073, CC BY 4.0.
Paper: Treutlein et al., Scientific Data 13:1283 (2026), doi:10.1038/s41597-026-08152-9.

Input:  data/raw/feederbw/feeder_metadata.csv (one row per feeder per metadata change date)
Output: outputs/feederbw/feeder_selection.csv  (latest metadata per feeder, scores, zip file)

Rule: a feeder is 'residential' if it serves >= 20 housing units and <= 2 commercial
connections. Feeders are ranked by battery kW per housing unit (the closest proxy for
price-steerable flexibility); PV, EV and heat-pump kW per unit are kept for later filters.
Measurements are zipped in blocks of 40 feeders (001-040, 041-080, ...).

Run: python scripts/feederbw_select.py
"""
# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
META = ROOT / "data/raw/feederbw/feeder_metadata.csv"
OUT = ROOT / "outputs/feederbw/feeder_selection.csv"
MIN_UNITS, MAX_COMMERCE = 20, 2


def main() -> None:
    m = pd.read_csv(META, parse_dates=["date"]).sort_values("date")
    first = m.groupby("feeder").first()
    last = m.groupby("feeder").last()
    g_cols = [c for c in m.columns if c.startswith("g") and c.endswith("_kWh")]
    out = last.copy()
    out["commercial_profile_kWh"] = last[g_cols].sum(axis=1)
    for c in ["batteries_kW", "PV_systems_kW", "EV_chargers_kW", "heat_pumps_kW"]:
        out[c.replace("_kW", "_growth_kW")] = last[c] - first[c]
        out[c.replace("_kW", "_kW_per_unit")] = last[c] / last["housing_units_count"]
    out["residential"] = (out.housing_units_count >= MIN_UNITS) & (
        out.industry_and_commerce_count <= MAX_COMMERCE)
    lo = (out.index - 1) // 40 * 40 + 1
    out["zip_file"] = [f"feeder_measurement_data_{a:03d}-{a + 39:03d}.zip" for a in lo]
    out = out.sort_values(["residential", "batteries_kW_per_unit"], ascending=False)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT)

    res = out[out.residential]
    print(f"metadata {m.date.min():%Y-%m-%d} .. {m.date.max():%Y-%m-%d}, "
          f"{m.feeder.nunique()} feeders, {len(res)} residential")
    print(f"battery kW, all feeders: {first.batteries_kW.sum():.0f} -> {last.batteries_kW.sum():.0f}")
    print(res.groupby("zip_file").agg(feeders=("residential", "size"),
                                      units=("housing_units_count", "sum"),
                                      battery_kW=("batteries_kW", "sum"),
                                      pv_kW=("PV_systems_kW", "sum")).round(0))
    print(res.head(15)[["housing_units_count", "batteries_kW", "PV_systems_kW",
                        "EV_chargers_kW", "batteries_kW_per_unit", "zip_file"]].round(2))


if __name__ == "__main__":
    main()
