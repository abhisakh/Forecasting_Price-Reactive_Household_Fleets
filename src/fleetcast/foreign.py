"""A herd from control logic the virtual battery does NOT contain (Study D).

The virtual battery's curves are cheapest-n, threshold (relative to the day's mean) and
staggered. The devices here follow documented rules of real home-energy software instead:

- evcc_battery   evcc "grid charging" of a home battery: charge from the grid whenever the price
                 is below a fixed limit the owner set (absolute, not relative to the day); in
                 normal operation the battery then covers the HOUSE LOAD whenever it can, so its
                 discharge follows the home's consumption, not the price.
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

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .data import TZ
from .strategies import _run

FOREIGN = ("evcc_battery", "optimizer", "ev_cheapest", "ev_continuous", "ev_limit")


HERD_RANGES = {  # the herd's settings (Study D truth)
    "batt_limit": (40.0, 110.0), "wear": (10.0, 40.0), "cap": (8.0, 12.0), "pmax": (4.0, 6.0),
    "car_kw": ((3.7, 7.4, 11.0), (0.15, 0.25, 0.60)), "arrive": (16.5, 20.5), "depart": (5.5, 8.5),
    "car_limit": (50.0, 100.0), "need_kwh": 8.0, "plug_prob": 0.7,
}


@dataclass
class ForeignConfig:
    n_devices: int = 371
    shares: dict = field(default_factory=lambda: {"evcc_battery": 0.4, "optimizer": 0.2, "ev_cheapest": 0.2,
                                                   "ev_continuous": 0.1, "ev_limit": 0.1})
    seed: int = 7
    ranges: dict = field(default_factory=lambda: dict(HERD_RANGES))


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
    t_local = price.index.tz_convert(TZ)
    p = price.to_numpy()
    day = pd.factorize(t_local.normalize())[0]
    hour = np.asarray(t_local.hour)
    hk = home_kw.reindex(price.index).fillna(0.3).clip(lower=0).to_numpy()
    out = {}
    for kind in FOREIGN:
        n = int(round(cfg.n_devices * cfg.shares.get(kind, 0.0)))
        if n == 0:
            out[kind] = np.zeros(len(p))
            continue
        if kind in ("evcc_battery", "optimizer"):
            g = _batteries(kind, p, day, hour, hk, n, rng, cfg.ranges)
        else:
            g = _cars(kind, p, t_local, rng, n, cfg.ranges, causal=causal)
        out[kind] = g.sum(axis=1) / 1000.0
    df = pd.DataFrame(out, index=price.index)
    df["total"] = df[list(FOREIGN)].sum(axis=1)
    return df
