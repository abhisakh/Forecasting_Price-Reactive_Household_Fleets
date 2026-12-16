"""A herd from control logic the virtual battery does NOT contain (Study D).

The virtual battery's curves are cheapest-n, threshold (relative to the day's mean) and
staggered. The devices here follow documented rules of real home-energy software instead:

- evcc_battery   evcc "grid charging" of a home battery: charge from the grid whenever the price
                 is below a fixed limit the owner set (absolute, not relative to the day); in
                 normal operation the battery then covers the HOUSE LOAD whenever it can, so its
                 discharge follows the home's consumption, not the price.
- flat_night     a home battery on a FLAT (night) tariff: it charges in a FIXED clock window
                 every night - the tariff says night is cheap, so the price never enters the
                 decision - and discharges to cover the house load. This is the behaviour the
                 detector must NOT mistake for price-following: on the GB data of Oct-Dec 2024
                 the night's cheapest hours and a fixed night window coincide on 68 % of days,
                 so without this family in the library a flat-rate charger is fitted by the
                 price-following curves.
- optimizer      an EMHASS-style home optimiser: each day it buys in the cheapest quarter-hours
                 before 15:00 and covers the house load in the dearest quarter-hours after 15:00,
                 but only for pairs that still pay after losses and an assumed wear cost.
- ev_cheapest    evcc charging plan, "cheapest": the car needs E kWh by departure; charge in the
                 cheapest quarter-hours between arrival and departure (crosses midnight).
- ev_continuous  evcc charging plan, "continuous": one block that ends at departure.
- ev_limit       evcc smart mode with a price limit: charge whenever the price is below the
                 limit; whatever is still missing is charged just before departure.

Settings differ per device (limits, wear cost, arrival/departure, daily energy, charger power),
and a tiny per-device price jitter breaks ties between equal hourly prices, so devices do not
all pick the same quarter-hour. Grid effect in MW (+ = import). Batteries: 95 % one-way
efficiency; cars: 90 % charging efficiency. Cars only charge (no vehicle-to-grid).
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .data import TZ
from .strategies import _run

# The families the model can be shown. `flat_night` is OPT-IN: it is not part of the default
# herd (so the German studies and their pinned numbers do not move), but the library can
# include it, and a herd can be built from it.
FOREIGN = ("evcc_battery", "optimizer", "ev_cheapest", "ev_continuous", "ev_limit")
OPTIONAL = ("flat_night", "ev_flat_night")

# The fixed-window EV charger: a car on an overnight SCHEDULE, not on the price.
#
# `flat_night` (a battery on a night tariff) charges in a fixed window AND discharges to
# cover the house load. A car cannot discharge to the grid for the house, so this family is
# UNIDIRECTIONAL: positive overnight charging power and strictly 0.0 during the day. That
# makes it a different shape from every other family in the library, and the reason it needs
# its own column rather than being folded into `flat_night`.
#
# The charging window is SMOOTH: each car starts at its own hour, drawn from a spread, so
# the fleet's average curve ramps up and down instead of being a step. The start and the
# duration are in the market's LOCAL time (`tz`), because a family that follows a fixed
# clock depends on it - the same reason `flat_night` does.
EV_FLAT_START_HOURS = (0.0, 2.0)   # the local hour the charging starts, spread
EV_FLAT_DURATION_H = 4.0           # how long it charges
EV_FLAT_KW = 7.35                  # the standard EV charger size


def _ev_flat_night(t_local: pd.DatetimeIndex, n: int, rng, R) -> np.ndarray:
    """A car charging on a fixed overnight schedule: charge-only, never discharging.

    Returns the per-device grid power (kW, + = import) for every quarter-hour. Each car
    starts at its own local hour in `ev_flat_start` and charges at `ev_flat_kw` for
    `ev_flat_duration_h` hours. The price is never consulted.
    """
    kw = float(R.get("ev_flat_kw", EV_FLAT_KW))
    start_lo, start_hi = R.get("ev_flat_start", EV_FLAT_START_HOURS)
    duration_h = float(R.get("ev_flat_duration_h", EV_FLAT_DURATION_H))
    start_h = rng.uniform(start_lo, start_hi, n)
    hours = np.asarray(t_local.hour + t_local.minute / 60.0)
    day = pd.factorize(t_local.normalize())[0]
    out = np.zeros((len(t_local), n))
    for d in np.unique(day):
        rows = np.flatnonzero(day == d)
        h = hours[rows]
        # The car starts at its own local hour, which is inside [start_lo, start_hi) - so the
        # whole window is inside the same local day. Hours BEFORE the earliest possible start
        # belong to the PREVIOUS night's window, so they are shifted by a day.
        elapsed = h + np.where(h < start_lo, 24.0, 0.0)
        for i in range(n):
            on = (elapsed >= start_h[i]) & (elapsed < start_h[i] + duration_h)
            out[rows[on], i] = kw
    return out


HERD_RANGES = {  # the herd's settings (Study D truth)
    "batt_limit": (40.0, 110.0), "wear": (10.0, 40.0), "cap": (8.0, 12.0), "pmax": (4.0, 6.0),
    "car_kw": ((3.7, 7.4, 11.0), (0.15, 0.25, 0.60)), "arrive": (16.5, 20.5), "depart": (5.5, 8.5),
    "car_limit": (50.0, 100.0), "need_kwh": 8.0, "plug_prob": 0.7,
    # a flat/night tariff's off-peak window. GB's Economy 7 runs 23:00-07:00, so that is
    # what a fixed-window charger does; it is NOT tuned to the data under test.
    "night_hours": (23, 0, 1, 2, 3, 4, 5, 6),
}


@dataclass
class ForeignConfig:
    n_devices: int = 371
    shares: dict = field(default_factory=lambda: {"evcc_battery": 0.4, "optimizer": 0.2, "ev_cheapest": 0.2,
                                                   "ev_continuous": 0.1, "ev_limit": 0.1})
    seed: int = 7
    ranges: dict = field(default_factory=lambda: dict(HERD_RANGES))
    # the market's local time. A family that follows a FIXED CLOCK (a night tariff) depends
    # on it; the default keeps the German studies exactly as they were.
    tz: str = TZ


def _house_kw(home_kw: np.ndarray, n: int, rng) -> np.ndarray:
    """Per-device house load (kW): the real average home profile x a random size, never < 0.05."""
    scale = rng.uniform(0.6, 1.6, n)
    return np.clip(home_kw[:, None] * scale[None, :], 0.05, None)


def _batteries(kind: str, price: np.ndarray, day: np.ndarray, hour: np.ndarray, home_kw, n, rng, R):
    cap = rng.uniform(*R["cap"], n)
    pmax = rng.uniform(*R["pmax"], n)
    eta = 0.95
    house = np.minimum(_house_kw(home_kw, n, rng), pmax[None, :])
    limit = rng.uniform(*R["batt_limit"], n)  # EUR/MWh spot equivalent of the owner's limit
    wear = rng.uniform(*R["wear"], n)
    # all per-device settings are drawn BEFORE the per-quarter-hour noise, so a shorter series
    # gets the same devices (needed for the no-look-ahead property of forecast curves)
    jit = rng.normal(0, 0.5, (len(price), n))
    if kind == "evcc_battery":
        cheap = (price[:, None] + jit) < limit[None, :]
        return _run(cheap * pmax[None, :], ~cheap * house, cap, pmax, eta, 0.2)
    if kind == "flat_night":
        # a FIXED window every night: the tariff decides, the price does not
        win = np.isin(hour, R.get("night_hours", (23, 0, 1, 2, 3, 4, 5)))
        return _run(win[:, None] * pmax[None, :], ~win[:, None] * house, cap, pmax, eta, 0.2)
    # optimizer
    d_in = np.zeros((len(price), n))
    d_out = np.zeros((len(price), n))
    for d in np.unique(day):
        idx = np.flatnonzero(day == d)
        early, late = idx[hour[idx] < 15], idx[hour[idx] >= 15]
        if len(early) == 0 or len(late) == 0:
            continue
        for i in range(n):
            pe = price[early] + jit[early, i]
            pl = price[late] + jit[late, i]
            buy = early[np.argsort(pe)]
            sell = late[np.argsort(-pl)]
            e_need = 0.0
            for k in range(min(len(buy), len(sell))):
                if price[sell[k]] * eta * eta - price[buy[k]] <= wear[i] or e_need >= cap[i]:
                    break
                d_in[buy[k], i] = pmax[i]
                d_out[sell[k], i] = house[sell[k], i]
                e_need += pmax[i] * 0.25 * eta
    return _run(d_in, d_out, cap, pmax, eta, 0.2)


def _cars(kind: str, price: np.ndarray, t_local: pd.DatetimeIndex, rng, n, R, causal: bool = False) -> np.ndarray:
    """causal=False (the simulated truth): a car plugged in on the evening of day D plans with
    the real prices of the next morning (published at 12:45 on D, so the car knows them).
    causal=True (for forecast curves): every value of day D may only use prices up to the end
    of D. Evening slots of D come from a plan in which the unknown next morning is replaced by
    THIS morning's prices; morning slots of D come from the real plan of the night before
    (its prices, D-1 evening and D morning, are known when D is forecast)."""
    T = len(price)
    p_ch = rng.choice(R["car_kw"][0], size=n, p=R["car_kw"][1])
    arrive = rng.uniform(*R["arrive"], n)
    depart = rng.uniform(*R["depart"], n)
    limit = rng.uniform(*R["car_limit"], n)
    base = int(rng.integers(2 ** 31))  # per-day streams: day d's draws do not depend on the series length
    hours = np.asarray(t_local.hour + t_local.minute / 60)
    day = pd.factorize(t_local.normalize())[0]
    jit = np.zeros((T, n))
    for d in range(day.max() + 1):
        rows = np.flatnonzero(day == d)
        jit[rows] = np.random.default_rng([base, d, 1]).normal(0, 0.5, (len(rows), n))
    grid = np.zeros((T, n))
    n_days = day.max() + 1
    for d in range(n_days):
        today = np.flatnonzero(day == d)
        tomorrow = np.flatnonzero(day == d + 1)
        rd = np.random.default_rng([base, d, 2])
        # optional day dependence (defaults: none): fewer plug-ins on Sat/Sun, more energy in winter
        first = today[0] if len(today) else 0
        weekend = t_local[first].day_of_week >= 5 if len(today) else False
        p_plug = R.get("plug_prob_weekend", R["plug_prob"]) if weekend else R["plug_prob"]
        doy = t_local[first].day_of_year if len(today) else 1
        winter = 1.0 + R.get("winter_extra", 0.0) * np.cos(2 * np.pi * (doy - 15) / 365.25)
        plugged = rd.random(n) <= p_plug  # plugged in and something needed tonight
        need_all = np.minimum(rd.lognormal(np.log(R["need_kwh"] * winter), 0.6, n), 40) / 0.9  # from the grid, incl. losses
        for i in range(n):
            if not plugged[i]:
                continue
            need_kwh = need_all[i]
            evening = today[hours[today] >= arrive[i]]
            tmorning = tomorrow[hours[tomorrow] < depart[i]]
            k_need = int(np.ceil(need_kwh / (p_ch[i] * 0.25)))

            def plan(idx_prices, idx_target):
                if len(idx_prices) == 0:
                    return np.array([], int)
                k = min(k_need, len(idx_prices))
                pp = price[idx_prices] + jit[idx_prices, i]
                pos = np.arange(len(idx_prices))
                if kind == "ev_cheapest":
                    pick = pos[np.argsort(pp, kind="stable")[:k]]
                elif kind == "ev_continuous":
                    pick = pos[-k:]
                else:  # ev_limit
                    below = pos[pp < limit[i]][:k]
                    rest = [q for q in pos[::-1] if q not in set(below)][: k - len(below)]
                    pick = np.r_[below, rest].astype(int)
                return idx_target[pick]

            if not causal or len(tomorrow) == 0 and not causal:
                tgt = plan(np.r_[evening, tmorning], np.r_[evening, tmorning])
            else:
                # evening slots of day D: next morning unknown -> this morning's prices stand in
                proxy = today[hours[today] < depart[i]]
                if len(tmorning):
                    proxy = proxy[:len(tmorning)]
                ev_plan = plan(np.r_[evening, proxy], np.r_[evening, -np.ones(len(proxy), int)])
                ev_part = ev_plan[np.isin(ev_plan, evening)]
                # morning slots of day D+1: the real plan (prices of D evening and D+1 morning are
                # both known when the forecast for D+1 is made)
                mo_plan = plan(np.r_[evening, tmorning], np.r_[evening, tmorning]) if len(tmorning) else np.array([], int)
                mo_part = mo_plan[np.isin(mo_plan, tmorning)]
                tgt = np.r_[ev_part, mo_part].astype(int)
            grid[tgt[tgt >= 0], i] = p_ch[i]
    return grid


def simulate_foreign(price: pd.Series, home_kw: pd.Series, cfg: ForeignConfig = ForeignConfig(),
                     causal: bool = False) -> pd.DataFrame:
    """Grid effect (MW) per behaviour and 'total'. home_kw: average real home load (kW, >= 0).
    causal=True only for forecast curves (cars plan the next morning without its prices)."""
    rng = np.random.default_rng(cfg.seed)
    t_local = price.index.tz_convert(cfg.tz)
    p = price.to_numpy()
    day = pd.factorize(t_local.normalize())[0]
    hour = np.asarray(t_local.hour)
    hk = home_kw.reindex(price.index).fillna(0.3).clip(lower=0).to_numpy()
    out = {}
    # the optional families join only when the caller asks for them by naming them in the
    # shares; the default herd (and every pinned German number) is unchanged
    kinds = list(FOREIGN) + [k for k in OPTIONAL if k in cfg.shares]
    for kind in kinds:
        n = int(round(cfg.n_devices * cfg.shares.get(kind, 0.0)))
        if n == 0:
            out[kind] = np.zeros(len(p))
            continue
        if kind in ("evcc_battery", "optimizer", "flat_night"):
            g = _batteries(kind, p, day, hour, hk, n, rng, cfg.ranges)
        elif kind == "ev_flat_night":
            g = _ev_flat_night(t_local, n, rng, cfg.ranges)
        else:
            g = _cars(kind, p, t_local, rng, n, cfg.ranges, causal=causal)
        out[kind] = g.sum(axis=1) / 1000.0
    df = pd.DataFrame(out, index=price.index)
    df["total"] = df[kinds].sum(axis=1)
    return df
