"""First estimate: how much money is at stake?

Three forecasts of the fleet part of the portfolio, each used as the amount
bought for that quarter-hour:

- blind:   ignores the fleet entirely (fleet = 0).
- average: learns an average daily fleet profile from past meter data
           (mean of the same local time of day over days d-29 .. d-2; day d-1
           is not complete when the 12:00 bid is made). This stands for a
           forecaster that "learns an average price reaction".
- lag2:    same local time two days earlier (the latest complete day of meter data
           a supplier realistically has when bidding at 12:00 the day before).
- lag1:    same local time the day before (optimistic: that day is not complete
           at bid time; shown as an upper bound for simple persistence).
- oracle:  knows the fleet's true reaction (a cheat). It marks the best case
           that a perfect price-aware model could reach after prices are out.

The saving a price-aware model can claim depends on which simple baseline it is
compared with, so results are reported against every baseline, not just one.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import pandas as pd

from .data import TZ
from .settlement import imbalance_cost, summarize
from .simulator import FleetConfig, simulate_cheapest_n


def average_profile_forecast(actual_mw: pd.Series, lookback_days: int = 28, lag_days: int = 2) -> pd.Series:
    """Mean of past days at the same local time of day, using only past data."""
    local = actual_mw.index.tz_convert(TZ)
    df = pd.DataFrame({"y": actual_mw.to_numpy(), "day": local.normalize().tz_localize(None), "tod": local.strftime("%H:%M")})
    wide = df.pivot_table(index="day", columns="tod", values="y", aggfunc="mean")
    # rolling mean over earlier days only: shift by lag, then average the window
    past = wide.shift(lag_days).rolling(lookback_days, min_periods=7).mean()
    stacked = past.stack().rename("f").reset_index()
    out = df.merge(stacked, on=["day", "tod"], how="left")["f"].fillna(0.0)
    return pd.Series(out.to_numpy(), index=actual_mw.index, name="average")


def persistence_forecast(actual_mw: pd.Series, lag_days: int) -> pd.Series:
    """Same local time of day, lag_days earlier (0 where not available)."""
    local = actual_mw.index.tz_convert(TZ)
    df = pd.DataFrame({"y": actual_mw.to_numpy(), "day": local.normalize().tz_localize(None), "tod": local.strftime("%H:%M")})
    wide = df.pivot_table(index="day", columns="tod", values="y", aggfunc="mean")
    past = wide.shift(lag_days).stack().rename("f").reset_index()
    out = df.merge(past, on=["day", "tod"], how="left")["f"].fillna(0.0)
    return pd.Series(out.to_numpy(), index=actual_mw.index, name=f"lag{lag_days}")


def run_first_estimate(market: pd.DataFrame, cfg: FleetConfig = FleetConfig(), warmup_days: int = 30) -> pd.DataFrame:
    """Simulate the fleet on real (or synthetic) prices and settle three forecasts."""
    sim = simulate_cheapest_n(market["da"], cfg)
    actual = sim["fleet_mw"]
    forecasts = {
        "blind": actual * 0.0,
        "average": average_profile_forecast(actual),
        "lag2": persistence_forecast(actual, 2),
        "lag1": persistence_forecast(actual, 1),
        "oracle": actual.copy(),
    }
    # skip the warm-up so the average forecast has history to learn from
    local_day = market.index.tz_convert(TZ).normalize()
    keep = local_day >= local_day.min() + pd.Timedelta(days=warmup_days)
    rows = []
    for name, bought in forecasts.items():
        cost = imbalance_cost(actual[keep], bought[keep], market["da"][keep], market["rebap"][keep])
        mae_kw = (actual[keep] - bought[keep]).abs().mean() / cfg.n_devices * 1000
        rows.append({"forecast": name, "mae_kw_per_device": mae_kw, **summarize(cost, actual[keep], bought[keep], cfg.n_devices)})
    return pd.DataFrame(rows).set_index("forecast")
