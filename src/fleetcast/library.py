"""Extended behaviour library for the virtual battery (one representative device per curve).

Families (documented control rules of home-energy software), DEFAULT settings only; the herd in
Study D uses random settings and mixes, so the library knows the families, not the parameters:

  cheapest_n, threshold, staggered       the original three (fleetcast/strategies.py)
  batt_limit_40/70/100                   evcc-style battery: grid charging below an absolute limit
                                         (EUR/MWh), otherwise covering the house load
  optimizer                              EMHASS-style: buy early, cover the evening house load in
                                         the dearest slots if it pays after losses + 25 EUR/MWh wear
  ev_cheapest, ev_continuous, ev_limit   car charging plans: arrive 18:00, leave 07:00, 8 kWh per
                                         night (+10 % losses), 11 kW; cheapest slots / one block
                                         before departure / below 75 EUR/MWh with top-up

Only public inputs are used: day-ahead prices and a standard household profile
(strategies.house_shape x 4,500 kWh/yr) instead of any meter data, so day D's curve is known
before day D. Units: kW per representative device (+ = import).
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import numpy as np
import pandas as pd

from .data import TZ
from .strategies import _run, house_shape, virtual_battery_responses

FAMILIES = {
    "original": ["cheapest_n", "threshold", "staggered"],
    "batt_limit": ["batt_limit_40", "batt_limit_70", "batt_limit_100"],
    "optimizer": ["optimizer"],
    "ev_cheapest": ["ev_cheapest"],
    "ev_continuous": ["ev_continuous"],
    "ev_limit": ["ev_limit"],
}
CAP, PMAX, ETA = 10.0, 5.0, 0.95


def _house(index) -> np.ndarray:
    return np.minimum(house_shape(index) * 4500 / 8766, PMAX)


def _batt_limit(price: np.ndarray, house: np.ndarray, limit: float) -> np.ndarray:
    cheap = price < limit
    return _run((cheap * PMAX)[:, None], (~cheap * house)[:, None], np.array([CAP]), np.array([PMAX]), ETA, 0.2)[:, 0]


def _optimizer(price, house, day, hour, wear: float = 25.0) -> np.ndarray:
    d_in, d_out = np.zeros(len(price)), np.zeros(len(price))
    for d in np.unique(day):
        idx = np.flatnonzero(day == d)
        early, late = idx[hour[idx] < 15], idx[hour[idx] >= 15]
        buy = early[np.argsort(price[early], kind="stable")]
        sell = late[np.argsort(-price[late], kind="stable")]
        e = 0.0
        for k in range(min(len(buy), len(sell))):
            if price[sell[k]] * ETA * ETA - price[buy[k]] <= wear or e >= CAP:
                break
            d_in[buy[k]], d_out[sell[k]] = PMAX, house[sell[k]]
            e += PMAX * 0.25 * ETA
    return _run(d_in[:, None], d_out[:, None], np.array([CAP]), np.array([PMAX]), ETA, 0.2)[:, 0]


def _car(price, t_local, kind: str, kw: float = 11.0, need: float = 8.0 / 0.9,
         arrive: float = 18.0, depart: float = 7.0, limit: float = 75.0) -> np.ndarray:
    hours = np.asarray(t_local.hour + t_local.minute / 60)
    day = pd.factorize(t_local.normalize())[0]
    k = int(np.ceil(need / (kw * 0.25)))
    out = np.zeros(len(price))
    def plan(prices_idx, target_idx):
        kk = min(k, len(prices_idx))
        if kk == 0:
            return np.array([], int)
        pos = np.arange(len(prices_idx))
        if kind == "ev_cheapest":
            pick = pos[np.argsort(price[prices_idx], kind="stable")[:kk]]
        elif kind == "ev_continuous":
            pick = pos[-kk:]
        else:
            below = pos[price[prices_idx] < limit][:kk]
            rest = [q for q in pos[::-1] if q not in set(below)][: kk - len(below)]
            pick = np.r_[below, rest].astype(int)
        return target_idx[pick]

    for d in range(day.max() + 1):  # causal, as in foreign._cars(causal=True)
        today, tomorrow = np.flatnonzero(day == d), np.flatnonzero(day == d + 1)
        evening, tmorning = today[hours[today] >= arrive], tomorrow[hours[tomorrow] < depart]
        proxy = today[hours[today] < depart]
        if len(tmorning):
            proxy = proxy[:len(tmorning)]
        ev = plan(np.r_[evening, proxy], np.r_[evening, -np.ones(len(proxy), int)])
        out[ev[np.isin(ev, evening)]] = kw
        if len(tmorning):
            mo = plan(np.r_[evening, tmorning], np.r_[evening, tmorning])
            out[mo[np.isin(mo, tmorning)]] = kw
    return out


GRID = {  # settings grid per family (grid=True): a non-negative mix of these approximates a spread
    "ev_cheapest": [dict(arrive=a, depart=d) for a in (17.0, 19.0, 21.0) for d in (6.0, 8.0)],
    "ev_continuous": [dict(depart=d) for d in (6.0, 7.0, 8.0)],
    "ev_limit": [dict(limit=lim) for lim in (50.0, 75.0, 100.0)],
}


def build_library(price: pd.Series, pv_fc_mw: pd.Series, grid: bool = False) -> pd.DataFrame:
    """All library curves in kW per representative device, indexed like `price`.
    grid=False: one default device per family; grid=True: the car families get a small grid of
    settings (arrival/departure times, price limits), see GRID."""
    t_local = price.index.tz_convert(TZ)
    p = price.to_numpy()
    house = _house(price.index)
    day = pd.factorize(t_local.normalize())[0]
    hour = np.asarray(t_local.hour)
    cols = virtual_battery_responses(price, pv_fc_mw, None)[FAMILIES["original"]].copy()
    for lim in (40, 70, 100):
        cols[f"batt_limit_{lim}"] = _batt_limit(p, house, lim)
    cols["optimizer"] = _optimizer(p, house, day, hour)
    for kind in ("ev_cheapest", "ev_continuous", "ev_limit"):
        if not grid:
            cols[kind] = _car(p, t_local, kind)
            continue
        for g in GRID[kind]:
            tag = "_".join(f"{k[0]}{v:g}" for k, v in g.items())
            cols[f"{kind}_{tag}"] = _car(p, t_local, kind, **g)
    return cols


# The library's OWN assumed setting ranges for its representative fleets. Deliberately not the
# herd's (foreign.HERD_RANGES): narrower or shifted, as a supplier would guess them from product
# defaults: battery limits 30-90 instead of 40-110, cars 17-21 h / 6-8 h instead of 16.5-20.5 /
# 5.5-8.5, all 11 kW instead of a 3.7/7.4/11 kW mix, 10 kWh per night instead of 8, plugged in
# 80 % instead of 70 % of nights, car limits 40-90 instead of 50-100. House load: standard profile.
LIBRARY_RANGES = {
    "batt_limit": (30.0, 90.0), "wear": (15.0, 35.0), "cap": (9.0, 11.0), "pmax": (4.5, 5.5),
    "car_kw": ((11.0,), (1.0,)), "arrive": (17.0, 21.0), "depart": (6.0, 8.0),
    "car_limit": (40.0, 90.0), "need_kwh": 10.0, "plug_prob": 0.8,
}
FLEET_FAMILIES = {"evcc_battery": "batt_fleet", "optimizer": "optimizer_fleet", "ev_cheapest": "ev_cheapest_fleet",
                  "ev_continuous": "ev_continuous_fleet", "ev_limit": "ev_limit_fleet"}


def build_fleet_library(price: pd.Series, pv_fc_mw: pd.Series, n_per_family: int = 60, seed: int = 999,
                        ranges: dict | None = None, cap_kwh: float = 10.0,
                        pmax_kw: float = 5.0, flat_rate: bool = False,
                        ev_flat_rate: bool = False,
                        tz: str = TZ) -> pd.DataFrame:
    """Library of representative FLEETS: per family the average device (kW) of a small simulated
    fleet with assumed setting ranges, plus the original three curves. A fleet average is smooth
    like a real herd; one device with fixed settings is spiky.
    ranges=None uses the library's own guesses (LIBRARY_RANGES); passing foreign.HERD_RANGES gives
    the method's ceiling (right families AND right settings, still fitted from meters).

    cap_kwh and pmax_kw are the device's energy and power. They set the price-steered curves
    and, unless `ranges` says otherwise, the fleet families too - so a market with a different
    battery fleet is modelled with its own devices (the MCS register: the real UK household
    battery is 6.9 kWh and 3.68 kW at the median, against the German 10 kWh / 5 kW).

    flat_rate=True adds the flat-rate (night-tariff) family `flat_rate_fleet`: a battery that
    charges in a FIXED clock window every night because the tariff says so, not because the
    price says so. It is opt-in because it changes every fit that searches the library, and
    the pinned German numbers must not move without a decision. Where the market's cheapest
    hours coincide with a fixed night window - as they do in GB in Oct-Dec 2024 - a
    flat-rate charger is otherwise fitted by the price-following curves.

    ev_flat_rate=True adds `ev_flat_rate`: a car on a fixed overnight SCHEDULE. It is
    UNIDIRECTIONAL (charge-only, never discharging to the house), so it is a different shape
    from the battery's flat-rate family and gets its own column rather than sharing one. It
    is opt-in for the same reason `flat_rate` is.

    tz is the market's local time: a family that follows a fixed clock depends on it."""
    from .foreign import ForeignConfig, simulate_foreign
    house_kw = pd.Series(house_shape(price.index) * 4500 / 8766, index=price.index)  # public profile
    used = dict(LIBRARY_RANGES if ranges is None else ranges)
    used["cap"] = (cap_kwh * 0.9, cap_kwh * 1.1)
    used["pmax"] = (pmax_kw * 0.9, pmax_kw * 1.1)
    cols = virtual_battery_responses(price, pv_fc_mw, None, cap_kwh, pmax_kw)[FAMILIES["original"]].copy()
    for fam, name in FLEET_FAMILIES.items():
        cfg = ForeignConfig(n_devices=n_per_family, shares={fam: 1.0}, seed=seed,
                            ranges=dict(used), tz=tz)
        cols[name] = simulate_foreign(price, house_kw, cfg, causal=True)[fam].to_numpy() * 1000 / n_per_family
    if flat_rate:
        cfg = ForeignConfig(n_devices=n_per_family, shares={"flat_night": 1.0}, seed=seed,
                            ranges=dict(used), tz=tz)
        cols["flat_rate_fleet"] = (simulate_foreign(price, house_kw, cfg, causal=True)["flat_night"]
                                   .to_numpy() * 1000 / n_per_family)
    if ev_flat_rate:
        cfg = ForeignConfig(n_devices=n_per_family, shares={"ev_flat_night": 1.0}, seed=seed,
                            ranges=dict(used), tz=tz)
        cols["ev_flat_rate"] = (simulate_foreign(price, house_kw, cfg, causal=True)["ev_flat_night"]
                                .to_numpy() * 1000 / n_per_family)
    return cols


def build_pv_battery_fleet(price: pd.Series, pv_fc_mw: pd.Series,
                           pv_kwp_per_home: np.ndarray, house_kwh_per_home: np.ndarray,
                           n_per_family: int = 60, seed: int = 999,
                           cap_kwh: float = 10.0, pmax_kw: float = 5.0, eta: float = 0.95,
                           pv_per_kwp: np.ndarray | None = None) -> pd.Series:
    """A PV-coupled SELF-CONSUMPTION battery fleet, kW per device (+ = import).

    A household with PV fills its battery from its own roof, so it is barely visible on the
    grid: charging on the surplus cuts the midday export, discharging into the house cuts the
    evening import. The grid effect is therefore p_in - p_out, which is what the battery engine
    already returns: charging on a surplus RAISES import-minus-export (less export), discharging
    into the house LOWERS it (less import).

    The fleet is built from the POPULATION's own installed PV per home and household
    consumption per home - both public metadata a supplier already has - and from no battery
    data at all. The curve is a property of the population, so it is rebuilt per portfolio
    rather than hard-coded; the DEVICE COUNT is never used here, which is what the study
    measures.
    """
    from .strategies import MixConfig, desires, home_profiles
    if pv_per_kwp is None:
        pv_per_kwp, load_shape = home_profiles(price.index, pv_fc_mw, None)
    else:
        # a local profile: kW of output per kWp of installed PV
        pv_per_kwp = np.asarray(pv_per_kwp, dtype=float)
        load_shape = house_shape(price.index)
    rng = np.random.default_rng(seed)
    cfg = MixConfig()
    n_pv, n_house = len(pv_kwp_per_home), len(house_kwh_per_home)
    # one device per sampled home; the engine runs the whole fleet in one pass
    kwp = np.asarray([pv_kwp_per_home[i % n_pv] for i in range(n_per_family)], dtype=float)
    kwh = np.asarray([house_kwh_per_home[i % n_house] for i in range(n_per_family)], dtype=float)
    cap = np.full(n_per_family, cap_kwh)
    pmax = np.full(n_per_family, pmax_kw)
    pv_kw = pv_per_kwp[:, None] * kwp[None, :]
    house_kw = load_shape[:, None] * (kwh / 8766.0)[None, :]
    d_in, d_out = desires("self_consumption", price, cap, pmax, eta, rng, cfg, pv_kw, house_kw)
    grid = _run(d_in, d_out, cap, pmax, eta, 0.5)
    return pd.Series(grid.mean(axis=1), index=price.index, name="pv_batt_fleet")


def without(lib: pd.DataFrame, family: str) -> pd.DataFrame:
    """The library without every curve of one family (works for default and grid libraries)."""
    if family in FLEET_FAMILIES and FLEET_FAMILIES[family] in lib.columns:
        return lib.drop(columns=FLEET_FAMILIES[family])
    if family == "batt_limit" or family == "original":
        return lib.drop(columns=FAMILIES[family])
    return lib.drop(columns=[c for c in lib.columns if c == family or c.startswith(family + "_")])
