"""Load and check market data: 15-minute day-ahead prices and reBAP.

All series are returned indexed by the UTC start of each quarter-hour.
German CSV exports use ';' as separator, ',' as decimal mark and local
(Europe/Berlin) times, so parsing is done explicitly here.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from pathlib import Path

import numpy as np
import pandas as pd

TZ = "Europe/Berlin"
QH = pd.Timedelta(minutes=15)
QH_DAY_AHEAD_START = pd.Timestamp("2025-10-01", tz=TZ)  # 15-min day-ahead market start
VALID_QH_PER_DAY = {92, 96, 100}  # DST spring day, normal day, DST autumn day
DA_LIMITS = (-600.0, 4000.0)  # sanity range only; check against current SDAC rules


def to_number(values: pd.Series) -> pd.Series:
    """Convert German-formatted numbers ('1.234,56', '-') to floats."""
    s = values.astype(str).str.strip()
    s = s.replace({"-": np.nan, "": np.nan, "nan": np.nan})
    s = s.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    return pd.to_numeric(s, errors="coerce")


def localize_berlin(naive: pd.Series, tz_labels: pd.Series | None = None) -> pd.DatetimeIndex:
    """Turn naive local times into UTC, handling the DST switch.

    If the file gives a timezone label per row (CET/CEST or MEZ/MESZ), it is
    used; otherwise the ambiguous autumn hour is inferred from row order.
    """
    naive = pd.to_datetime(naive)
    if tz_labels is not None:
        offset_h = tz_labels.astype(str).str.upper().str.strip().map(
            {"CET": 1, "MEZ": 1, "CEST": 2, "MESZ": 2, "UTC": 0}
        )
        if offset_h.isna().any():
            bad = tz_labels[offset_h.isna()].unique()[:5]
            raise ValueError(f"Unknown timezone labels: {bad}")
        utc = naive - pd.to_timedelta(offset_h, unit="h")
        return pd.DatetimeIndex(utc).tz_localize("UTC")
    local = pd.DatetimeIndex(naive).tz_localize(TZ, ambiguous="infer", nonexistent="shift_forward")
    return local.tz_convert("UTC")


def _find_column(columns, *keywords: str) -> str:
    for col in columns:
        low = col.lower()
        if all(k.lower() in low for k in keywords):
            return col
    raise KeyError(f"No column containing {keywords} in {list(columns)}")


def load_smard_day_ahead(path: str | Path, value_col: str | None = None) -> pd.Series:
    """Load SMARD day-ahead prices (quarter-hour resolution).

    Accepts either the file built from the SMARD chart-data API
    (columns utc_start, da_eur_mwh) or a manual SMARD 'Großhandelspreise' export.

    Expected columns: 'Datum von' (dd.mm.yyyy HH:MM, local time) and a price
    column for Germany/Luxembourg in €/MWh. Pass value_col if the name differs.
    """
    head = Path(path).read_text(encoding="utf-8-sig").split("\n", 1)[0]
    if head.startswith("utc_start"):
        # file built from the SMARD chart-data API: ISO UTC timestamps, dot decimals
        df = pd.read_csv(path)
        s = pd.Series(df["da_eur_mwh"].to_numpy(), index=pd.DatetimeIndex(pd.to_datetime(df["utc_start"], utc=True)), name="da_eur_mwh")
        return s[s.index >= QH_DAY_AHEAD_START.tz_convert("UTC")].dropna().sort_index()
    df = pd.read_csv(path, sep=";", dtype=str, encoding="utf-8-sig")
    time_col = _find_column(df.columns, "datum")
    value_col = value_col or _find_column(df.columns, "deutschland")
    times = pd.to_datetime(df[time_col], format="%d.%m.%Y %H:%M")
    idx = localize_berlin(times)
    s = pd.Series(to_number(df[value_col]).to_numpy(), index=idx, name="da_eur_mwh")
    s = s[s.index >= QH_DAY_AHEAD_START.tz_convert("UTC")]
    return s.dropna().sort_index()


def load_rebap(
    path: str | Path,
    date_col: str | None = None,
    time_col: str | None = None,
    tz_col: str | None = None,
    value_col: str | None = None,
) -> pd.Series:
    """Load a netztransparenz.de reBAP CSV export.

    The export has a date column, a 'von' (from) time column, usually a
    timezone column, and reBAP columns. reBAP is symmetric, so the first
    column mentioning 'rebap' (the deficit price) is used unless value_col is
    given. Check the column names of your download and pass them if needed.
    """
    df = pd.read_csv(path, sep=";", dtype=str, encoding="utf-8-sig")
    date_col = date_col or _find_column(df.columns, "datum")
    time_col = time_col or _find_column(df.columns, "von")
    if tz_col is None:
        try:
            tz_col = _find_column(df.columns, "zeitzone")
        except KeyError:
            tz_col = None
    value_col = value_col or _find_column(df.columns, "rebap")
    naive = pd.to_datetime(df[date_col] + " " + df[time_col], format="%d.%m.%Y %H:%M")
    idx = localize_berlin(naive, df[tz_col] if tz_col else None)
    s = pd.Series(to_number(df[value_col]).to_numpy(), index=idx, name="rebap_eur_mwh")
    return s.dropna().sort_index()


def check_quarter_hours(s: pd.Series) -> pd.DataFrame:
    """Return the local days whose number of quarter-hours is not 92/96/100,
    plus any duplicated timestamps. An empty frame means the series is clean."""
    problems = []
    dupes = s.index[s.index.duplicated()]
    for t in dupes:
        problems.append({"day": t.tz_convert(TZ).date(), "issue": f"duplicate {t}"})
    counts = s.groupby(s.index.tz_convert(TZ).date).size()
    for day, n in counts.items():
        if n not in VALID_QH_PER_DAY:
            problems.append({"day": day, "issue": f"{n} quarter-hours"})
    if len(counts):
        all_days = pd.date_range(min(counts.index), max(counts.index), freq="D").date
        for day in sorted(set(all_days) - set(counts.index)):
            problems.append({"day": day, "issue": "missing day (0 quarter-hours)"})
    return pd.DataFrame(problems, columns=["day", "issue"])


def check_price_range(s: pd.Series, limits=DA_LIMITS) -> pd.Series:
    """Values outside the expected range (worth a look, not necessarily wrong)."""
    lo, hi = limits
    return s[(s < lo) | (s > hi)]


def align_market(da: pd.Series, rebap: pd.Series) -> pd.DataFrame:
    """Keep only quarter-hours present in both series."""
    df = pd.concat([da.rename("da"), rebap.rename("rebap")], axis=1, join="inner")
    return df.dropna()


def daily_cheapest_hours(prices: pd.Series, n_hours: int = 4, tz: str = TZ) -> dict:
    """The day's n cheapest hours, by local clock hour.

    The window a price-following fleet charges in: the day's cheapest hours of the
    day-ahead price. Returns {local day: frozenset(hours)} for every day with at
    least n_hours priced hours.

    The price may be on any grid: it is averaged to the hour first, so a 15-minute
    and an hourly market give the same answer.
    """
    loc = prices.index.tz_convert(tz).tz_localize(None)
    hourly = pd.Series(prices.to_numpy(), index=loc).groupby(loc.floor("h")).mean()
    return {day: frozenset(v.nsmallest(n_hours).index.hour)
            for day, v in hourly.groupby(hourly.index.normalize()) if len(v) >= n_hours}


def cheap_window_mask(index: pd.DatetimeIndex, cheap: dict, tz: str = TZ) -> np.ndarray:
    """True for the quarter-hours that fall inside their own day's cheap window."""
    loc = index.tz_convert(tz).tz_localize(None)
    days = loc.normalize()
    hours = loc.hour.to_numpy()
    out = np.zeros(len(index), dtype=bool)
    for day, hs in cheap.items():
        out |= np.asarray(days == day) & np.isin(hours, list(hs))
    return out


def synthetic_market(start: str = "2025-10-01", days: int = 120, seed: int = 0) -> pd.DataFrame:
    """Made-up prices with a German-like daily shape, ONLY for testing the code.

    Never report results from this: real reBAP and day-ahead prices are needed.
    """
    rng = np.random.default_rng(seed)
    local = pd.date_range(start, periods=days, freq="D", tz=TZ)
    idx = pd.date_range(local[0], local[-1] + pd.Timedelta(days=1), freq=QH, tz=TZ, inclusive="left")
    hour = idx.hour + idx.minute / 60
    day_level = np.repeat(rng.normal(90, 25, days + 2), 96)[: len(idx)]
    shape = 25 * np.cos((hour - 19) / 24 * 2 * np.pi) - 30 * np.exp(-((hour - 13) ** 2) / 6)
    da = day_level + shape + rng.normal(0, 8, len(idx))
    rebap = da + 40 * rng.standard_t(3, len(idx))
    return pd.DataFrame({"da": da, "rebap": rebap}, index=idx.tz_convert("UTC"))
