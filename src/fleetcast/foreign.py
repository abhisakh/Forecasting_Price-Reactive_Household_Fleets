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


@dataclass
class ForeignConfig:
    n_devices: int = 371
    shares: dict = field(default_factory=lambda: {"evcc_battery": 0.4, "optimizer": 0.2, "ev_cheapest": 0.2,
                                                   "ev_continuous": 0.1, "ev_limit": 0.1})
    seed: int = 7


def _house_kw(home_kw: np.ndarray, n: int, rng) -> np.ndarray:
    """Per-device house load (kW): the real average home profile x a random size, never < 0.05."""
    scale = rng.uniform(0.6, 1.6, n)
    return np.clip(home_kw[:, None] * scale[None, :], 0.05, None)


def _batteries(kind: str, price: np.ndarray, day: np.ndarray, hour: np.ndarray, home_kw, n, rng):
    cap = rng.uniform(8, 12, n)
    pmax = rng.uniform(4, 6, n)
    eta = 0.95
    house = np.minimum(_house_kw(home_kw, n, rng), pmax[None, :])
    jit = rng.normal(0, 0.5, (len(price), n))
    if kind == "evcc_battery":
        limit = rng.uniform(40, 110, n)  # EUR/MWh spot equivalent of the owner's limit
        cheap = (price[:, None] + jit) < limit[None, :]
        return _run(cheap * pmax[None, :], ~cheap * house, cap, pmax, eta, 0.2)
    # optimizer
    wear = rng.uniform(10, 40, n)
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


def _cars(kind: str, price: np.ndarray, t_local: pd.DatetimeIndex, rng, n) -> np.ndarray:
    T = len(price)
    p_ch = rng.choice([3.7, 7.4, 11.0], size=n, p=[0.15, 0.25, 0.60])
    arrive = rng.uniform(16.5, 20.5, n)
    depart = rng.uniform(5.5, 8.5, n)
    limit = rng.uniform(50, 100, n)
    hours = np.asarray(t_local.hour + t_local.minute / 60)
    day = pd.factorize(t_local.normalize())[0]
    jit = rng.normal(0, 0.5, (T, n))
    grid = np.zeros((T, n))
    for d in range(day.max()):
        today, tomorrow = np.flatnonzero(day == d), np.flatnonzero(day == d + 1)
        for i in range(n):
            if rng.random() < 0.3:  # not plugged in or nothing needed tonight
                continue
            need_kwh = min(rng.lognormal(np.log(8), 0.6), 40) / 0.9  # from the grid, incl. losses
            win = np.r_[today[hours[today] >= arrive[i]], tomorrow[hours[tomorrow] < depart[i]]]
            if len(win) == 0:
                continue
            k = int(np.ceil(need_kwh / (p_ch[i] * 0.25)))
            k = min(k, len(win))
            if kind == "ev_cheapest":
                pick = win[np.argsort(price[win] + jit[win, i], kind="stable")[:k]]
            elif kind == "ev_continuous":
                pick = win[-k:]
            else:  # ev_limit
                below = win[(price[win] + jit[win, i]) < limit[i]][:k]
                rest = k - len(below)
                pick = np.r_[below, [w for w in win[::-1] if w not in set(below)][:rest]] if rest > 0 else below
            grid[np.asarray(pick, int), i] = p_ch[i]
    return grid


def simulate_foreign(price: pd.Series, home_kw: pd.Series, cfg: ForeignConfig = ForeignConfig()) -> pd.DataFrame:
    """Grid effect (MW) per behaviour and 'total'. home_kw: average real home load (kW, >= 0)."""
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
            g = _batteries(kind, p, day, hour, hk, n, rng)
        else:
            g = _cars(kind, p, t_local, rng, n)
        out[kind] = g.sum(axis=1) / 1000.0
    df = pd.DataFrame(out, index=price.index)
    df["total"] = df[list(FOREIGN)].sum(axis=1)
    return df
