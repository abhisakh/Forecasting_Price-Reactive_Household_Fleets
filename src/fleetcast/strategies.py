"""A mixed fleet: several battery control strategies side by side (test bench).

Every strategy runs on the same battery physics (capacity, power, one-way efficiency,
state of charge kept within limits); they differ only in *when* they want to charge
and discharge:

- cheapest_n:    charge from the grid in the N cheapest quarter-hours of the day, sell
                 in the M dearest (N, M from the battery's own size; two-way, after MiSpeL).
- threshold:     charge whenever the price is more than delta below the day's mean, sell
                 whenever it is more than delta above it (delta differs per device).
- staggered:     a VPP-style operator spreads the fleet: charge at half power over the 2N
                 cheapest quarter-hours and sell at half power over the 2M dearest.
- self_consumption: a solar home with no price signal: store own PV surplus, cover the
                 house's own use later. Its grid effect is measured against the same home
                 without a battery (+ = less export / more import, − = less import).

Sign convention: + = more import from the grid, − = more export (or less import).
PV per home = national PV output / an *effective* capacity of 83.3 GW x kWp. Dividing by the
installed 121 GW would understate each home (the national peak is reached when many systems
are not at full output); 83.3 GW is the national PV energy of Oct 2025 - Sep 2026 (83.3 TWh)
divided by a typical German yield of 1,000 kWh per kWp. It is one fixed constant, so no
forecast depends on later data.
House load = a household-style daily shape (night trough, morning bump, evening peak around
19:30, higher in winter), mean 1, scaled to each home's annual use. It replaces the national
load shape, which peaks around 10:00 and is far flatter than a home's.

Two studies use this module:
- Study A ("battery"): the supplier is assumed to forecast household load and PV perfectly,
  so the meter total is only the batteries' grid effect. For self-consumption homes that
  effect is a difference to the same home without a battery; mixing it with the absolute
  grid power of the other strategies is coherent only under that assumption.
- Study B ("household"): the meter total is household load - rooftop PV + battery effect +
  noise, as on a real supplier's meters (columns house_mw, pv_mw).
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .data import TZ
from .simulator import DT_H, daily_price_ranks

STRATEGIES = ("cheapest_n", "threshold", "staggered", "self_consumption")
EFFECTIVE_PV_GW = 83.3  # national PV energy Oct 2025 - Sep 2026 (TWh) / 1,000 kWh per kWp


@dataclass
class MixConfig:
    n_devices: int = 1000
    shares: dict = field(default_factory=lambda: {"cheapest_n": 0.3, "threshold": 0.2,
                                                   "staggered": 0.2, "self_consumption": 0.3})
    capacity_kwh: tuple[float, float] = (8.0, 12.0)
    power_kw: tuple[float, float] = (4.0, 6.0)
    efficiency_one_way: float = 0.95
    pv_kwp: tuple[float, float] = (6.0, 12.0)
    house_kwh_per_year: tuple[float, float] = (3000.0, 6000.0)
    threshold_eur: tuple[float, float] = (10.0, 40.0)
    slack_qh: tuple[int, int] = (0, 2)
    initial_soc: float = 0.5
    seed: int = 0


def house_shape(index: pd.DatetimeIndex) -> np.ndarray:
    """Household-style load shape with mean 1 over a day and over a year (no data used)."""
    local = index.tz_convert(TZ)
    h = local.hour + local.minute / 60 + 0.125

    def daily(x):
        return (0.25 + 0.45 * np.exp(-((x - 7.5) / 1.2) ** 2) + 0.25 * np.exp(-((x - 12.5) / 1.5) ** 2)
                + 1.0 * np.exp(-((x - 19.5) / 1.8) ** 2))
    grid = np.arange(96) / 4 + 0.125
    day_part = daily(np.asarray(h)) / daily(grid).mean()
    season = 1 + 0.25 * np.cos(2 * np.pi * (local.day_of_year - 15) / 365.25)
    return day_part * np.asarray(season)


def home_profiles(index: pd.DatetimeIndex, pv_mw: pd.Series, load_mw: pd.Series | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Per-kWp PV output (kW/kWp) and the household load shape (mean 1). load_mw is unused
    (kept for backwards compatibility)."""
    pv_per_kwp = (pv_mw.reindex(index).interpolate().fillna(0.0) / (EFFECTIVE_PV_GW * 1000)).clip(lower=0).to_numpy()
    return pv_per_kwp, house_shape(index)


def _run(desired_in, desired_out, cap, pmax, eta, soc0):
    """Battery engine. desired_in/out(t) -> kW arrays per device; returns grid kW (T x n)."""
    T = desired_in.shape[0]
    soc = soc0 * cap
    grid = np.empty((T, cap.size))
    for t in range(T):
        p_in = np.minimum(np.minimum(desired_in[t], pmax), (cap - soc) / (eta * DT_H))
        p_out = np.minimum(np.minimum(desired_out[t], pmax), soc * eta / DT_H)
        p_in = np.where(p_out > 0, 0.0, p_in)
        soc = np.clip(soc + p_in * eta * DT_H - p_out / eta * DT_H, 0.0, cap)
        grid[t] = p_in - p_out
    return grid


def desires(strategy: str, prices: pd.Series, cap, pmax, eta, rng, cfg: MixConfig, pv_kw=None, house_kw=None):
    """Desired charge / discharge power (kW, T x n) for one strategy."""
    n = cap.size
    p = prices.to_numpy()
    if strategy == "self_consumption":
        surplus = pv_kw - house_kw
        return np.clip(surplus, 0, None), np.clip(-surplus, 0, None)
    asc, desc = daily_price_ranks(prices)
    slack = rng.integers(cfg.slack_qh[0], cfg.slack_qh[1] + 1, n)
    n_in = np.ceil(cap / (pmax * eta * DT_H)).astype(int) + slack
    n_out = np.ceil(cap * eta / (pmax * DT_H)).astype(int) + slack
    if strategy == "cheapest_n":
        want_in = asc[:, None] < n_in[None, :]
        want_out = (desc[:, None] < n_out[None, :]) & ~want_in
        return want_in * pmax[None, :], want_out * pmax[None, :]
    if strategy == "staggered":
        want_in = asc[:, None] < 2 * n_in[None, :]
        want_out = (desc[:, None] < 2 * n_out[None, :]) & ~want_in
        return want_in * (pmax / 2)[None, :], want_out * (pmax / 2)[None, :]
    if strategy == "threshold":
        day = prices.index.tz_convert(TZ).date
        mean = prices.groupby(day).transform("mean").to_numpy()
        delta = rng.uniform(*cfg.threshold_eur, n)
        want_in = p[:, None] < (mean[:, None] - delta[None, :])
        want_out = p[:, None] > (mean[:, None] + delta[None, :])
        return want_in * pmax[None, :], want_out * pmax[None, :]
    raise ValueError(strategy)


def simulate_mix(prices: pd.Series, pv_mw: pd.Series, load_mw: pd.Series, cfg: MixConfig = MixConfig()) -> pd.DataFrame:
    """Mixed fleet. Returns MW per strategy (hidden truth) and 'total' (what the meters show)."""
    rng = np.random.default_rng(cfg.seed)
    pv_per_kwp, load_shape = home_profiles(prices.index, pv_mw, load_mw)
    out = {}
    total_kwp, total_kwh = 0.0, 0.0
    for s in STRATEGIES:
        n = int(round(cfg.n_devices * cfg.shares.get(s, 0.0)))
        if n == 0:
            out[s] = np.zeros(len(prices))
            continue
        cap = rng.uniform(*cfg.capacity_kwh, n)
        pmax = rng.uniform(*cfg.power_kw, n)
        kwp = rng.uniform(*cfg.pv_kwp, n)  # every home has rooftop PV and a house load
        kwh = rng.uniform(*cfg.house_kwh_per_year, n)
        total_kwp += kwp.sum()
        total_kwh += kwh.sum()
        pv_kw = house_kw = None
        if s == "self_consumption":  # only this strategy needs per-home time series (saves memory)
            pv_kw = pv_per_kwp[:, None] * kwp[None, :]
            house_kw = load_shape[:, None] * (kwh / 8766.0)[None, :]
        d_in, d_out = desires(s, prices, cap, pmax, cfg.efficiency_one_way, rng, cfg, pv_kw, house_kw)
        out[s] = _run(d_in, d_out, cap, pmax, cfg.efficiency_one_way, cfg.initial_soc).sum(axis=1) / 1000.0
    df = pd.DataFrame(out, index=prices.index)
    df["total"] = df[list(STRATEGIES)].sum(axis=1)  # Study A: battery effect only
    df["house_mw"] = load_shape * total_kwh / 8766.0 / 1000.0  # Study B parts (MW)
    df["pv_mw"] = pv_per_kwp * total_kwp / 1000.0
    df.attrs["total_kwp"], df.attrs["total_kwh"] = total_kwp, total_kwh
    return df


def virtual_battery_responses(prices: pd.Series, pv_mw: pd.Series, load_mw: pd.Series,
                              cap_kwh: float = 10.0, pmax_kw: float = 5.0) -> pd.DataFrame:
    """One representative battery per strategy (10 kWh, 5 kW, 9 kWp, 4,500 kWh/yr), in kW.

    cap_kwh and pmax_kw are the device's energy and power: the defaults are the German
    assumption, and a market with a different battery fleet must pass its own (the MCS
    register gives the real UK household battery as 6.9 kWh and 3.68 kW at the median).

    These are the building blocks of the virtual-fleet-battery model: the fleet total is
    modelled as a weighted sum of them. Only public inputs are used (prices, PV, load shape).
    """
    cfg = MixConfig(slack_qh=(1, 1), threshold_eur=(25.0, 25.0))
    rng = np.random.default_rng(0)
    pv_per_kwp, load_shape = home_profiles(prices.index, pv_mw, load_mw)
    cap, pmax = np.array([float(cap_kwh)]), np.array([float(pmax_kw)])
    pv_kw = pv_per_kwp[:, None] * 9.0
    house_kw = load_shape[:, None] * (4500.0 / 8766.0)
    cols = {}
    for s in STRATEGIES:
        d_in, d_out = desires(s, prices, cap, pmax, cfg.efficiency_one_way, rng, cfg, pv_kw, house_kw)
        cols[s] = _run(d_in, d_out, cap, pmax, cfg.efficiency_one_way, 0.5)[:, 0]
    return pd.DataFrame(cols, index=prices.index)
