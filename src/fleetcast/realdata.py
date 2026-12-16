"""Loaders for the real FeederBW data (2023-04 .. 2025-03) and matching hourly prices.

All series are indexed by the UTC start of the interval. Files are described in
docs/DATA_SOURCES.md and produced by scripts/feederbw_prepare.py.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data/raw"
FBW = RAW / "feederbw"

# Public holidays in Baden-Wuerttemberg (Netze BW area) inside the data period, plus
# 24 and 31 December, which behave like holidays for household load.
BW_HOLIDAYS = pd.to_datetime([
    "2023-04-07", "2023-04-10", "2023-05-01", "2023-05-18", "2023-05-29", "2023-06-08",
    "2023-10-03", "2023-11-01", "2023-12-24", "2023-12-25", "2023-12-26", "2023-12-31",
    "2024-01-01", "2024-01-06", "2024-03-29", "2024-04-01", "2024-05-01", "2024-05-09",
    "2024-05-20", "2024-05-30", "2024-10-03", "2024-11-01", "2024-12-24", "2024-12-25",
    "2024-12-26", "2024-12-31", "2025-01-01", "2025-01-06",
]).date


def study_c_feeders() -> pd.DataFrame:
    """The 26 residential feeders chosen for Study C, with metadata."""
    return pd.read_csv(ROOT / "outputs/feederbw/study_c_feeders.csv", index_col=0)


def load_feeders_15min() -> pd.DataFrame:
    """Quarter-hour mean active power (kW) per feeder; columns are int feeder ids."""
    df = pd.read_csv(FBW / "feeders_15min_kW.csv", index_col=0)
    df.index = pd.to_datetime(df.index, utc=True)
    df.columns = df.columns.astype(int)
    return df


def to_hourly(qh: pd.DataFrame, min_quarters: int = 4) -> pd.DataFrame:
    """Hourly mean of quarter-hours; an hour needs `min_quarters` valid quarters."""
    g = qh.resample("1h")
    return g.mean().where(g.count() >= min_quarters)


def load_prices_hourly() -> pd.Series:
    df = pd.read_csv(RAW / "smard_day_ahead_hourly_2023_2025.csv", index_col=0)
    df.index = pd.to_datetime(df.index, utc=True)
    return df["da_eur_mwh"]


def load_weather_hourly() -> pd.DataFrame:
    """Long table: feeder, utc hour, air_temperature_C, direct/diffuse radiation W/m2."""
    w = pd.read_csv(FBW / "weather_hourly.csv")
    w["timestamp_UTC"] = pd.to_datetime(w["timestamp_UTC"], utc=True)
    w["ghi_W_m2"] = w["direct_radiation_W_m2"] + w["diffuse_radiation_W_m2"]
    return w


def day_type(index_utc: pd.DatetimeIndex) -> pd.Series:
    """0 = workday, 1 = Saturday, 2 = Sunday or BW holiday (local Berlin date)."""
    loc = index_utc.tz_convert("Europe/Berlin")
    dt = np.where(loc.day_of_week == 5, 1, 0)
    dt = np.where((loc.day_of_week == 6) | np.isin(loc.date, BW_HOLIDAYS), 2, dt)
    return pd.Series(dt, index=index_utc)


def fill_feeder_gaps(qh: pd.DataFrame, report: dict | None = None) -> tuple[pd.DataFrame, float]:
    """Fill missing quarter-hours per feeder using only its own PAST:
    1. the same quarter-hour 1, 2, ..., 9 weeks earlier (same weekday),
    2. else the median of all earlier values at that quarter-hour of the day (expanding, past only),
    3. else (only possible in the first days of the series, inside the warm-up that no score
       uses) the first later value at that quarter-hour of the day.
    Returns (filled, share of cells that were missing); `report` receives the counts per rule."""
    out = qh.copy()
    n_missing = int(out.isna().to_numpy().sum())
    for weeks in range(1, 10):
        out = out.fillna(qh.shift(96 * 7 * weeks))
    after_weeks = int(out.isna().to_numpy().sum())
    loc = out.index.tz_convert("Europe/Berlin")
    qod = np.asarray(loc.hour * 4 + loc.minute // 15)
    past_med = qh.groupby(qod).transform(lambda s: s.expanding().median().shift(1))
    out = out.fillna(past_med)
    after_median = int(out.isna().to_numpy().sum())
    out = out.fillna(qh.groupby(qod).transform("bfill"))
    if report is not None:
        report.update(missing=n_missing, same_weekday_past=n_missing - after_weeks,
                      past_median=after_weeks - after_median, first_later_value=after_median,
                      left_missing=int(out.isna().to_numpy().sum()))
    return out, n_missing / out.size


def temperature_qh(index: pd.DatetimeIndex, feeders: list[int]) -> pd.Series:
    """Mean air temperature over the given feeders, hourly values held for each quarter-hour."""
    w = load_weather_hourly()
    t = w[w.feeder.isin(feeders)].groupby("timestamp_UTC")["air_temperature_C"].mean()
    return t.reindex(index, method="ffill")


def national_pv_forecast_qh(index: pd.DatetimeIndex) -> pd.Series:
    """SMARD day-ahead PV forecast for Germany in MW (public the day before)."""
    f = pd.read_csv(RAW / "smard_solar_load_2019_2025.csv")
    f.index = pd.to_datetime(f.pop("utc_start"), utc=True)
    return (f["pv_fc"] * 4).reindex(index).interpolate().fillna(0.0)
