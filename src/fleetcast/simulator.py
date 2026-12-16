"""Household battery fleet simulator (the test bench, not the product).

First version: one strategy type, "cheapest-N / dearest-N", which mimics
simple vendor software after MiSpeL. Every day, each battery charges from the
grid in its N cheapest quarter-hours and sells back in its M dearest ones,
within its energy and power limits. N and M follow from the battery itself:
N = quarter-hours needed to fill it from empty, M = quarter-hours needed to empty
it when full (after losses), each plus the same small random slack. So every
device plans about one full, energy-neutral cycle per day. Devices differ in size and in N/M, but all
react to the same public day-ahead price, so they move largely together.

Sign convention: positive power = import from the grid, negative = export.
Base household load is left out on purpose: in the first estimate it is
assumed to be forecast equally well with or without the add-on, so it cancels.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .data import TZ

DT_H = 0.25  # hours per quarter-hour


@dataclass
class FleetConfig:
    n_devices: int = 1000
    capacity_kwh: tuple[float, float] = (8.0, 12.0)  # uniform range
    power_kw: tuple[float, float] = (4.0, 6.0)
    efficiency_one_way: float = 0.95  # about 90 % round trip
    slack_qh: tuple[int, int] = (0, 2)  # extra quarter-hours added to both N and M (inclusive)
    initial_soc: float = 0.5  # share of capacity
    max_export_kw: float | None = None  # None = may sell back to the grid (after MiSpeL);
    # a number = discharge only to cover the household's own use, up to this power (before MiSpeL)
    seed: int = 0


def daily_price_ranks(prices: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Rank of each quarter-hour within its local day: 0 = cheapest / dearest."""
    day = prices.index.tz_convert(TZ).date
    asc = prices.groupby(day).rank(method="first", ascending=True).to_numpy() - 1
    desc = prices.groupby(day).rank(method="first", ascending=False).to_numpy() - 1
    return asc.astype(int), desc.astype(int)


def simulate_cheapest_n(prices: pd.Series, cfg: FleetConfig = FleetConfig(), return_device_peaks: bool = False):
    """Simulate the fleet on a day-ahead price series.

    Returns a frame with total fleet grid power in MW ('fleet_mw') and the
    mean state of charge ('mean_soc'), indexed like `prices`. With
    return_device_peaks=True it also returns a (days x devices) array of each
    device's highest state of charge per local day, to check every device, not
    just the fleet average.
    """
    rng = np.random.default_rng(cfg.seed)
    n = cfg.n_devices
    cap = rng.uniform(*cfg.capacity_kwh, n)
    pmax = rng.uniform(*cfg.power_kw, n)
    eta = cfg.efficiency_one_way
    slack = rng.integers(cfg.slack_qh[0], cfg.slack_qh[1] + 1, n)
    n_cheap = np.ceil(cap / (pmax * eta * DT_H)).astype(int) + slack  # fill from empty
    n_dear = np.ceil(cap * eta / (pmax * DT_H)).astype(int) + slack  # empty when full

    soc = cfg.initial_soc * cap  # kWh
    rank_asc, rank_desc = daily_price_ranks(prices)
    fleet_kw = np.empty(len(prices))
    mean_soc = np.empty(len(prices))
    day_codes = pd.factorize(prices.index.tz_convert(TZ).date)[0]
    peaks = np.zeros((day_codes.max() + 1, n)) if return_device_peaks else None

    for t in range(len(prices)):
        charge = rank_asc[t] < n_cheap
        discharge = (rank_desc[t] < n_dear) & ~charge
        # grid-side power limited by power rating and by remaining energy
        p_in = np.where(charge, np.minimum(pmax, (cap - soc) / (eta * DT_H)), 0.0)
        p_cap = pmax if cfg.max_export_kw is None else np.minimum(pmax, cfg.max_export_kw)
        p_out = np.where(discharge, np.minimum(p_cap, soc * eta / DT_H), 0.0)
        soc = soc + p_in * eta * DT_H - p_out / eta * DT_H
        soc = np.clip(soc, 0.0, cap)  # guard against rounding
        fleet_kw[t] = p_in.sum() - p_out.sum()
        mean_soc[t] = (soc / cap).mean()
        if peaks is not None:
            np.maximum(peaks[day_codes[t]], soc / cap, out=peaks[day_codes[t]])

    out = pd.DataFrame({"fleet_mw": fleet_kw / 1000.0, "mean_soc": mean_soc}, index=prices.index)
    return (out, peaks) if return_device_peaks else out
