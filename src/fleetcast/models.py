"""Forecasters that only see what a supplier sees: portfolio totals, public prices, weather.

All are evaluated day by day. For day D they may use totals up to day D-2 (the newest
complete meter data at the 12:00 bid on D-1) and public inputs for day D: the day-ahead
prices (published ~12:45 on D-1) and the day-ahead PV forecast. So these are the
"after prices are published" forecasts used to correct the position intraday.

- virtual_battery: the fleet total is a non-negative weighted sum of a few virtual
  batteries, one per strategy type, each driven by day D's prices (and PV). Weights are
  refitted every day on a rolling window. The weights say "how much of each behaviour"
  the hidden fleet contains, which is interpretable and needs few data.
- ridge: a generic, structure-free ML baseline: linear model on price-rank, relative price,
  hour-of-day and PV features, refitted every day on the same window.
- hybrid: virtual battery first, then gradient boosting learns its remaining error. Variant
  "curves" sees only the virtual-battery curves and forecast; variant "full" also sees the raw
  price/PV/time features. Training targets are the virtual battery's own day-by-day forecasts,
  which use only past data, so no look-ahead enters.
- gbm: the strongest generic baseline: gradient-boosted trees (scikit-learn
  HistGradientBoostingRegressor) on the same features plus the day's price level and spread,
  refitted every `refit_days` days on a longer window. Optional: needs scikit-learn.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from itertools import combinations

import numpy as np
import pandas as pd

from .data import TZ
from .simulator import daily_price_ranks

PV_SCALE_MW = 60_000.0  # fixed normaliser for PV features (German PV peak is ~58 GW)


def nnls_small(A: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Non-negative least squares for a handful of columns, by trying every subset."""
    k = A.shape[1]
    best, best_err = np.zeros(k), float(np.sum(y ** 2))
    for r in range(1, k + 1):
        for cols in combinations(range(k), r):
            w, *_ = np.linalg.lstsq(A[:, cols], y, rcond=None)
            if np.all(w >= 0):
                err = float(np.sum((y - A[:, cols] @ w) ** 2))
                if err < best_err:
                    best_err, best = err, np.zeros(k)
                    best[list(cols)] = w
    return best


def _day_codes(index: pd.DatetimeIndex) -> np.ndarray:
    return pd.factorize(index.tz_convert(TZ).normalize())[0]


def virtual_battery_forecast(total_mw: pd.Series, responses_kw: pd.DataFrame, lag: int = 2,
                             window: int = 28, min_days: int = 7) -> tuple[pd.Series, pd.DataFrame]:
    """Forecast and the fitted weights per day (weights ~ number of devices per behaviour)."""
    day = _day_codes(total_mw.index)
    A_all = responses_kw.to_numpy() / 1000.0  # kW per virtual battery -> MW
    y_all = total_mw.to_numpy()
    fc = np.zeros(len(y_all))
    weights = np.full((day.max() + 1, A_all.shape[1]), np.nan)
    for d in range(day.max() + 1):
        train = (day <= d - lag) & (day > d - lag - window)
        if np.unique(day[train]).size < min_days:
            continue
        w = nnls_small(A_all[train], y_all[train])
        weights[d] = w
        today = day == d
        fc[today] = A_all[today] @ w
    return pd.Series(fc, index=total_mw.index, name="virtual_battery"), pd.DataFrame(weights, columns=responses_kw.columns)


def ridge_features(prices: pd.Series, pv_fc_mw: pd.Series) -> np.ndarray:
    asc, desc = daily_price_ranks(prices)
    local = prices.index.tz_convert(TZ)
    g = prices.groupby(local.date)
    rel = ((prices - g.transform("mean")) / g.transform("std").replace(0, 1)).to_numpy()
    n_day = g.transform("size").to_numpy()
    rank = asc / n_day
    hour = np.eye(24)[local.hour]
    # fixed constant (about the national PV peak), never a statistic of the series itself,
    # so a forecast for day D cannot depend on data after D
    pv = (pv_fc_mw.reindex(prices.index).fillna(0.0) / PV_SCALE_MW).to_numpy()
    return np.column_stack([np.ones(len(prices)), rank, rank ** 2, rel, np.clip(rel, -3, 3) ** 2,
                            asc < 8, asc < 16, desc < 8, desc < 16, pv, pv * rank, hour])


def ridge_forecast(total_mw: pd.Series, prices: pd.Series, pv_fc_mw: pd.Series, lag: int = 2,
                   window: int = 28, lam: float = 1.0, min_days: int = 7) -> pd.Series:
    X = ridge_features(prices, pv_fc_mw)
    y = total_mw.to_numpy()
    day = _day_codes(total_mw.index)
    fc = np.zeros(len(y))
    reg = lam * np.eye(X.shape[1])
    reg[0, 0] = 0.0
    for d in range(day.max() + 1):
        train = (day <= d - lag) & (day > d - lag - window)
        if np.unique(day[train]).size < min_days:
            continue
        Xt = X[train]
        beta = np.linalg.solve(Xt.T @ Xt + reg, Xt.T @ y[train])
        today = day == d
        fc[today] = X[today] @ beta
    return pd.Series(fc, index=total_mw.index, name="ridge")


def gbm_features(prices: pd.Series, pv_fc_mw: pd.Series) -> np.ndarray:
    local = prices.index.tz_convert(TZ)
    g = prices.groupby(local.date)
    extra = np.column_stack([prices.to_numpy(), g.transform("mean").to_numpy(), g.transform("std").to_numpy(),
                             (prices - g.transform("min")).to_numpy(), (g.transform("max") - prices).to_numpy(),
                             local.hour + local.minute / 60, local.day_of_week])
    base = ridge_features(prices, pv_fc_mw)[:, 1:11]  # rank, rank², rel, rel², cheapest/dearest flags, pv, pv*rank
    return np.column_stack([base, extra])


def gbm_forecast(total_mw: pd.Series, prices: pd.Series, pv_fc_mw: pd.Series, lag: int = 2,
                 window: int = 56, refit_days: int = 7, min_days: int = 7, seed: int = 0) -> pd.Series:
    """Gradient-boosting baseline; raises ImportError if scikit-learn is missing."""
    from sklearn.ensemble import HistGradientBoostingRegressor

    X = gbm_features(prices, pv_fc_mw)
    y = total_mw.to_numpy()
    day = _day_codes(total_mw.index)
    fc = np.zeros(len(y))
    model = None
    for d in range(day.max() + 1):
        if model is None or d % refit_days == 0:
            train = (day <= d - lag) & (day > d - lag - window)
            if np.unique(day[train]).size >= min_days:
                model = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=31,
                                                      l2_regularization=1.0, random_state=seed)
                model.fit(X[train], y[train])
        if model is not None:
            today = day == d
            fc[today] = model.predict(X[today])
    return pd.Series(fc, index=total_mw.index, name="gbm")


def hybrid_forecast(total_mw: pd.Series, responses_kw: pd.DataFrame, prices: pd.Series, pv_fc_mw: pd.Series,
                    variant: str = "curves", lag: int = 2, window: int = 56, refit_days: int = 7,
                    min_days: int = 7, seed: int = 0) -> pd.Series:
    """Virtual battery + gradient boosting on its remaining error (needs scikit-learn)."""
    from sklearn.ensemble import HistGradientBoostingRegressor

    vb, _ = virtual_battery_forecast(total_mw, responses_kw, lag=lag)
    resid = (total_mw - vb).to_numpy()
    curves = responses_kw.to_numpy() / 1000.0
    X = np.column_stack([curves, vb.to_numpy()])
    if variant == "full":
        X = np.column_stack([X, gbm_features(prices, pv_fc_mw)])
    elif variant != "curves":
        raise ValueError(variant)
    day = _day_codes(total_mw.index)
    have_vb = vb.to_numpy() != 0  # days before the virtual battery had enough history carry no target
    corr = np.zeros(len(resid))
    model = None
    for d in range(day.max() + 1):
        if model is None or d % refit_days == 0:
            train = (day <= d - lag) & (day > d - lag - window) & have_vb
            if np.unique(day[train]).size >= min_days:
                model = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=31,
                                                      l2_regularization=1.0, random_state=seed)
                model.fit(X[train], resid[train])
        if model is not None:
            today = day == d
            corr[today] = model.predict(X[today])
    return pd.Series(vb.to_numpy() + corr, index=total_mw.index, name=f"hybrid_{variant}")
