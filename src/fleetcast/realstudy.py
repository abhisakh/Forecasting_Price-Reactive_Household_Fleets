"""Study C machinery: real FeederBW load + a simulated price-steered layer.

Stage 1  real feeders alone (no herd): today's baseline and the placebo test
Stage 2  real feeders + simulated price layer: the supplier's normal forecast, which knows
         nothing about prices, loses accuracy (cost of ignoring the herd)
Stage 3  the price-aware forecasters (same as Studies A/B) on stage-2 totals

The supplier's normal forecast here is learned from the meters (no formula is known for real
homes): ridge regression on quarter-hour-of-day x day type, the national day-ahead PV forecast
x hour, and heating degrees x day period; refitted daily on 56 days of meter data up to D-2.
It never sees prices. The forecasters then model y - normal forecast, exactly as in Study B.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import realdata as rd
from .evaluation import Context, forecasters
from .models import PV_SCALE_MW, _day_codes
from .strategies import MixConfig, simulate_mix, virtual_battery_responses

PRICE_STRATEGIES = ("cheapest_n", "threshold", "staggered")
PRICE_SHARES = {"cheapest_n": 0.4, "threshold": 0.3, "staggered": 0.3}
WARMUP_DAYS = 60  # normal forecast needs 56 days + lag before it is complete


@dataclass
class RealData:
    y_real: pd.Series        # MW, sum of the 26 feeders (gaps filled)
    homes: int
    price: pd.Series         # EUR/MWh per quarter-hour (hourly prices held)
    pv_fc: pd.Series         # MW, national day-ahead PV forecast
    temp: pd.Series          # deg C
    responses: pd.DataFrame  # kW, representative price-steered batteries (public inputs only)
    battery_kw_mean: float   # installed battery kW in these feeders (mean of start and end)
    filled_share: float      # share of feeder quarter-hour CELLS filled (not of portfolio quarter-hours)
    gap_report: dict | None = None
    pv_scale_mw: float = 60_000.0  # the market's PV peak in MW, for the PV feature
    tz: str = "Europe/Berlin"      # the market's local time for the hour-of-day masks


def load_real() -> RealData:
    sel = rd.study_c_feeders()
    meta = pd.read_csv(rd.ROOT / "outputs/feederbw/feeder_selection.csv", index_col=0).loc[sel.index]
    qh = rd.load_feeders_15min()[sel.index.tolist()]
    gap_report: dict = {}
    filled, share = rd.fill_feeder_gaps(qh, gap_report)
    idx = filled.index
    price = rd.load_prices_hourly().reindex(idx, method="ffill")
    pv_fc = rd.national_pv_forecast_qh(idx)
    temp = rd.temperature_qh(idx, sel.index.tolist())
    resp = virtual_battery_responses(price, pv_fc, None)[list(PRICE_STRATEGIES)]
    bat = (meta["batteries_kW"] - meta["batteries_growth_kW"] / 2).sum()
    return RealData(filled.sum(axis=1) / 1000.0, int(sel["housing_units"].sum()), price, pv_fc,
                    temp, resp, float(bat), share, gap_report)


def headroom(index: pd.DatetimeIndex) -> np.ndarray:
    """Share of an existing self-consumption battery left free for price trading (assumption).

    In winter a PV battery sits nearly empty (little surplus), so most of it is free: 0.85 in
    mid-January. In summer it is filled by the roof every day, so little is free: 0.25 in
    mid-July. Smooth cosine in between. Used only for the 'existing batteries' scenario, so the
    overlay does not use power and energy the real batteries already use in the measured data.
    """
    doy = np.asarray(index.tz_convert("Europe/Berlin").day_of_year)
    return 0.55 + 0.30 * np.cos(2 * np.pi * (doy - 15) / 365.25)


def price_layer(data: RealData, n_devices: int, seed: int = 0, with_headroom: bool = False) -> pd.Series:
    """Grid effect (MW) of n simulated price-steered batteries (8-12 kWh, 4-6 kW, two-way,
    95 % one-way efficiency, so every cycle imports more than it exports). With headroom, the
    layer is scaled by the free share of existing batteries (equivalent to fewer active devices)."""
    cfg = MixConfig(n_devices=n_devices, shares=PRICE_SHARES, seed=seed)
    layer = simulate_mix(data.price, data.pv_fc, None, cfg)["total"]
    return layer * headroom(layer.index) if with_headroom else layer


def normal_features(index: pd.DatetimeIndex, pv_fc: pd.Series, temp: pd.Series,
                    pv_scale_mw: float = PV_SCALE_MW,
                    tz: str = "Europe/Berlin") -> np.ndarray:
    """Calendar, PV and heating features. pv_scale_mw normalises the PV column so
    that it has the same scale as the calendar indicators; it is the market's
    PV peak in MW (German ~58 GW), so it has to be set for any other market.
    tz is the market's local time: the hour-of-day masks (calendar slots and the
    PV columns) have to line up with the price and the PV series.""" 
    loc = index.tz_convert(tz)
    qod = np.asarray(loc.hour * 4 + loc.minute // 15)
    dtype = rd.day_type(index).to_numpy()
    cal = np.eye(288)[qod * 3 + dtype]
    hour = np.asarray(loc.hour)
    pv = pv_fc.to_numpy() / pv_scale_mw
    pvh = np.column_stack([pv * (hour == h) for h in range(5, 22)])
    hdd = np.clip(16.0 - temp.to_numpy(), 0, None) / 10.0
    hddp = np.column_stack([hdd * ((hour >= a) & (hour < b)) for a, b in [(0, 6), (6, 12), (12, 18), (18, 24)]])
    return np.column_stack([cal, pvh, hddp])


def normal_forecast(y: pd.Series, data: RealData, lag: int = 2, window: int = 56, lam: float = 0.1) -> pd.Series:
    """Supplier's normal forecast: no prices, refitted daily on meters up to D-2."""
    X = normal_features(y.index, data.pv_fc, data.temp, data.pv_scale_mw, data.tz)
    yy = y.to_numpy()
    day = _day_codes(y.index)
    fc = np.full(len(yy), np.nan)
    reg = lam * np.eye(X.shape[1])
    for d in range(day.max() + 1):
        train = (day <= d - lag) & (day > d - lag - window)
        if np.unique(day[train]).size < 28:
            continue
        Xt = X[train]
        beta = np.linalg.solve(Xt.T @ Xt + reg, Xt.T @ yy[train])
        today = day == d
        fc[today] = X[today] @ beta
    return pd.Series(fc, index=y.index, name="normal")


def context_for(data: RealData) -> Context:
    return Context(market=pd.DataFrame({"da": data.price}), smard=pd.DataFrame({"pv_fc": data.pv_fc}),
                   cfg=MixConfig(n_devices=data.homes), sim=pd.DataFrame(), responses=data.responses)


def evaluate(y: pd.Series, base_fc: pd.Series, data: RealData, herd: pd.Series, base_real: pd.Series):
    """All forecasts of y, scored per home after the warm-up."""
    ctx = context_for(data)
    resid = y - base_fc
    fc = {"normal forecast only (no prices)": base_fc}
    fc.update({f"residual: {k}": base_fc + v for k, v in forecasters(ctx, resid.fillna(0.0)).items()})
    joint, W = joint_forecasters(y, data)
    fc.update(joint)
    fc["oracle (herd known exactly)"] = base_real + herd
    day = _day_codes(y.index)
    keep = (day >= WARMUP_DAYS) & base_fc.notna().to_numpy() & base_real.notna().to_numpy()
    rows = {}
    for name, f in fc.items():
        err = (y - f)[keep]
        rows[name] = {"mae_kw_per_home": err.abs().mean() / data.homes * 1000,
                      "rmse_kw_per_home": np.sqrt((err ** 2).mean()) / data.homes * 1000}
    return pd.DataFrame(rows).T, W.iloc[WARMUP_DAYS:].mean(), keep


def heldout(y: pd.Series, data: RealData, keep) -> pd.DataFrame:
    """Joint models with one price behaviour removed from the virtual battery."""
    rows = []
    for s_out in PRICE_STRATEGIES:
        joint, _ = joint_forecasters(y, data, data.responses.drop(columns=s_out))
        row = {"behaviour missing from model": s_out}
        for k, f in joint.items():
            if "ridge" in k or "normal + GBM" in k:
                continue  # these do not use the curves
            row[k] = (y - f)[keep].abs().mean() / data.homes * 1000
        rows.append(row)
    return pd.DataFrame(rows)


# --- Joint models: the supplier's normal regression extended by price information --------
# A normal forecast learned from meters that already contain the herd absorbs the herd's
# average daily shape, so price models fitted afterwards on its residual see a distorted
# signal. The natural add-on is therefore to EXTEND the supplier's regression: same calendar
# and weather terms plus either the virtual-battery curves (weights >= 0) or generic price
# features, all fitted together on meters up to D-2.

def joint_forecast(y: pd.Series, data: RealData, extra: np.ndarray, nonneg: bool, lag: int = 2,
                   window: int = 56, lam: float = 0.1) -> tuple[pd.Series, pd.DataFrame]:
    """Ridge on [normal features | extra]; extra columns unpenalised and optionally >= 0."""
    Xn = normal_features(y.index, data.pv_fc, data.temp, data.pv_scale_mw, data.tz)
    X = np.column_stack([Xn, extra])
    k_n, k_e = Xn.shape[1], extra.shape[1]
    yy = y.to_numpy()
    day = _day_codes(y.index)
    fc = np.full(len(yy), np.nan)
    W = np.full((day.max() + 1, k_e), np.nan)
    for d in range(day.max() + 1):
        train = (day <= d - lag) & (day > d - lag - window)
        if np.unique(day[train]).size < 28:
            continue
        active = np.ones(k_e, bool)
        for _ in range(k_e + 1):  # active set: drop curves with negative weight, refit
            cols = np.r_[np.arange(k_n), k_n + np.flatnonzero(active)]
            Xt = X[train][:, cols]
            reg = np.zeros(len(cols)); reg[:k_n] = lam
            beta = np.linalg.solve(Xt.T @ Xt + np.diag(reg) + 1e-9 * np.eye(len(cols)), Xt.T @ yy[train])
            we = beta[k_n:]
            if not nonneg or np.all(we >= 0) or not active.any():
                break
            idx_act = np.flatnonzero(active)
            active[idx_act[np.argmin(we)]] = False
        w_full = np.zeros(k_e); w_full[np.flatnonzero(active)] = beta[k_n:]
        W[d] = w_full
        today = day == d
        fc[today] = X[today][:, cols] @ beta
    return pd.Series(fc, index=y.index), pd.DataFrame(W)


def boost_residual(y: pd.Series, first: pd.Series, X: np.ndarray, lag: int = 2, window: int = 56,
                   refit_days: int = 7, seed: int = 0) -> pd.Series:
    """Gradient boosting on the remaining error of a first-stage forecast (needs scikit-learn)."""
    from sklearn.ensemble import HistGradientBoostingRegressor

    resid = (y - first).to_numpy()
    ok = ~np.isnan(resid)
    day = _day_codes(y.index)
    corr = np.zeros(len(resid))
    model = None
    for d in range(day.max() + 1):
        if model is None or d % refit_days == 0:
            train = (day <= d - lag) & (day > d - lag - window) & ok
            if np.unique(day[train]).size >= 14:
                model = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=31,
                                                      l2_regularization=1.0, random_state=seed)
                model.fit(X[train], resid[train])
        if model is not None:
            today = day == d
            corr[today] = model.predict(X[today])
    return first + corr


def joint_forecasters(y: pd.Series, data: RealData, responses: pd.DataFrame | None = None) -> tuple[dict, pd.DataFrame]:
    from .models import gbm_features, ridge_features

    resp = data.responses if responses is None else responses
    curves = resp.to_numpy() / 1000.0
    out = {}
    jvb, W = joint_forecast(y, data, curves, nonneg=True)
    W.columns = resp.columns
    out["joint: normal + virtual battery"] = jvb
    rf = ridge_features(data.price, data.pv_fc)[:, 1:11]
    out["joint: normal + ridge price features"] = joint_forecast(y, data, rf, nonneg=False)[0]
    try:
        gf = gbm_features(data.price, data.pv_fc)
        out["joint VB + GBM on curves + raw features (hybrid B)"] = boost_residual(
            y, jvb, np.column_stack([curves, jvb.fillna(0).to_numpy(), gf]))
        normal = normal_forecast(y, data)
        out["normal + GBM on raw price features"] = boost_residual(y, normal, gf)
    except ImportError:
        pass
    return out, W
