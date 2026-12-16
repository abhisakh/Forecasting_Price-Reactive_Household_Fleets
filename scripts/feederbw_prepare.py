"""Convert FeederBW 1-minute feeder parquet files to one small 15-minute CSV (run on the Mac).

Input (data/raw/feederbw/, see docs/DATA_SOURCES.md):
  feeder_measurement_data_041-080/feeder_NNN.parquet  1-min, columns incl. timestamp_UTC,
                                                      timestamp_CET_CEST, active_power_kW, ...
  weather_data.parquet                                hourly ICON-D2 per feeder
  feeder_metadata.csv
Output:
  data/raw/feederbw/feeders_15min_kW.csv   UTC quarter-hour start x feeder, mean active power kW
  data/raw/feederbw/weather_hourly.csv     UTC hour x feeder: air_temperature_C, direct/diffuse_radiation_W_m2
  outputs/feederbw/feeder_quality.csv      coverage, level and sign checks per feeder

Conventions: 15-min value = mean of the 1-min values whose UTC timestamp falls in
[t, t+15 min). FeederBW does not document whether 1-min stamps mark the start or the end of
the minute; the possible 1-minute shift is negligible at 15 minutes. A quarter-hour is kept
only if at least 12 of its 15 minutes are present.

Needs pyarrow (pip install pyarrow). Run: python scripts/feederbw_prepare.py
"""
# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/feederbw"
OUT_Q = ROOT / "outputs/feederbw/feeder_quality.csv"
MIN_MINUTES = 12


def load_feeder(path: Path) -> pd.Series:
    df = pd.read_parquet(path, columns=["timestamp_UTC", "active_power_kW"])
    t = pd.to_datetime(df["timestamp_UTC"], utc=True)
    s = pd.Series(df["active_power_kW"].to_numpy(float), index=t).sort_index()
    s = s[~s.index.duplicated()]
    g = s.resample("15min")
    q = g.mean().where(g.count() >= MIN_MINUTES)
    return q.rename(int(path.stem.split("_")[-1]))


def prepare_weather(feeders: list[int]) -> pd.DataFrame:
    """Hourly weather for the given feeders -> data/raw/feederbw/weather_hourly.csv."""
    import pyarrow.parquet as pq
    schema = pq.read_schema(RAW / "weather_data.parquet")
    print("weather schema:", ", ".join(f"{f.name}:{f.type}" for f in schema))
    w = pd.read_parquet(RAW / "weather_data.parquet",
                        columns=["feeder", "timestamp_UTC", "air_temperature_C",
                                 "direct_radiation_W/m2", "diffuse_radiation_W/m2"])
    w = w.rename(columns={"direct_radiation_W/m2": "direct_radiation_W_m2",
                          "diffuse_radiation_W/m2": "diffuse_radiation_W_m2"})
    w["feeder"] = pd.to_numeric(w["feeder"], errors="coerce")
    w = w[w["feeder"].isin(feeders)].copy()
    w["timestamp_UTC"] = pd.to_datetime(w["timestamp_UTC"], utc=True)
    w = w.sort_values(["timestamp_UTC", "feeder"])
    w.to_csv(RAW / "weather_hourly.csv", index=False, float_format="%.2f")
    return w


def main() -> None:
    import sys
    if "--weather-only" in sys.argv:
        q = pd.read_csv(OUT_Q, index_col=0)
        w = prepare_weather([int(f) for f in q.index])
        print(f"weather rows kept: {len(w)}, {w.timestamp_UTC.min()} .. {w.timestamp_UTC.max()}")
        return
    files = sorted(RAW.glob("feeder_measurement_data_*/feeder_*.parquet"))
    if not files:
        raise SystemExit(f"no feeder parquet files under {RAW}")
    meta = pd.read_csv(RAW / "feeder_metadata.csv", parse_dates=["date"]).sort_values("date")
    last = meta.groupby("feeder").last()

    cols, rows = [], []
    for f in files:
        s = load_feeder(f)
        cols.append(s)
        idx_local = s.index.tz_convert("Europe/Berlin")
        summer_noon = s[(idx_local.month.isin([5, 6, 7])) & (idx_local.hour.isin([12, 13]))]
        night = s[idx_local.hour.isin([2, 3])]
        units = last.loc[s.name, "housing_units_count"] if s.name in last.index else float("nan")
        rows.append({
            "feeder": s.name, "first": s.first_valid_index(), "last": s.last_valid_index(),
            "coverage_pct": 100 * s.notna().mean(),
            "mean_kW": s.mean(), "p01_kW": s.quantile(0.01), "p99_kW": s.quantile(0.99),
            "share_negative_pct": 100 * (s < 0).mean(),
            "summer_noon_mean_kW": summer_noon.mean(), "night_mean_kW": night.mean(),
            "housing_units": units, "mean_kW_per_unit": s.mean() / units,
        })
        print(f"feeder {s.name:3d}: {rows[-1]['coverage_pct']:5.1f}% covered, "
              f"mean {rows[-1]['mean_kW']:6.1f} kW, noon(summer) {rows[-1]['summer_noon_mean_kW']:6.1f}, "
              f"night {rows[-1]['night_mean_kW']:6.1f}, negative {rows[-1]['share_negative_pct']:4.1f}%")

    wide = pd.concat(cols, axis=1).sort_index()
    wide.index.name = "utc_start"
    wide.to_csv(RAW / "feeders_15min_kW.csv", float_format="%.3f")
    q = pd.DataFrame(rows).set_index("feeder")
    OUT_Q.parent.mkdir(parents=True, exist_ok=True)
    q.to_csv(OUT_Q, float_format="%.3f")

    try:
        w = prepare_weather([int(c) for c in wide.columns])
        print(f"weather rows kept: {len(w)}")
    except Exception as e:  # keep the feeder output even if weather fails
        print(f"WEATHER STEP FAILED: {type(e).__name__}: {e}")
        print("Run: python scripts/feederbw_prepare.py --weather-only   and paste the output")

    print(f"\n{wide.shape[1]} feeders, {wide.index.min()} .. {wide.index.max()}, {len(wide)} quarter-hours")
    print("Sign check: if summer-noon means are well below night means (or negative), positive "
          "active power = consumption and PV export shows as negative.")


if __name__ == "__main__":
    main()
