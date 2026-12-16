"""Study E: candidate improvements to the learning, each testable on its own.

Every function here is an ALTERNATIVE to one piece of the Study D baseline (joint virtual
battery with the fleet library, fleetcast/library.py). They are not stacked: Study E switches on
one at a time, so the effect of each can be read off separately.

step "gating"    boosting on the virtual battery's remainder only when the virtual battery sees a
                 herd (its fitted herd signal in the training window above a threshold); otherwise
                 the plain joint virtual battery. Targets the placebo harm of boosting.
step "daytype"   every library curve split into a workday and a weekend/holiday copy (separate
                 counts), plus for the car families a copy scaled by heating degrees (more energy
                 when cold). Lets the learned mix differ by day type and season.
step "settings"  instead of one representative fleet per family with guessed settings, several
                 fleets per family covering different setting ranges; the non-negative weights then
                 pick the mix, i.e. the settings are learned from the meters.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import numpy as np
import pandas as pd

from .foreign import ForeignConfig, simulate_foreign
from .library import FAMILIES, LIBRARY_RANGES
from .models import _day_codes
from .strategies import house_shape, virtual_battery_responses
from . import realstudy as rs

GATE_KW_PER_HOME = 0.01  # herd signal needed before boosting is allowed (about 1/4 of the baseline MAE)


def herd_signal(y: pd.Series, data, curves_kw: np.ndarray, homes: int, lag: int = 2, window: int = 28,
                W: pd.DataFrame | None = None):
    """Per day: mean |fitted herd| (kW per home) in the training window of the joint virtual battery.
    Uses the same daily refits as rs.joint_forecast (weights known on day D from data up to D-2);
    pass W (the weights from that fit) to avoid fitting twice."""
    if W is None:
        _, W = rs.joint_forecast(y, data, curves_kw / 1000.0, nonneg=True)
    day = _day_codes(y.index)
    sig = np.full(day.max() + 1, np.nan)
    A = curves_kw / 1000.0
    for d in range(day.max() + 1):
        w = W.iloc[d].to_numpy()
        if np.isnan(w).any():
            continue
        train = (day <= d - lag) & (day > d - lag - window)
        if train.any():
            sig[d] = np.abs(A[train] @ w).mean() / homes * 1000
    return sig


def gated_hybrid(y: pd.Series, data, curves_kw: np.ndarray, homes: int, threshold: float = GATE_KW_PER_HOME):
    """Joint VB; on days where the herd signal exceeds `threshold`, add the GBM correction."""
    from .models import gbm_features
    jl, W = rs.joint_forecast(y, data, curves_kw / 1000.0, nonneg=True)
    gf = gbm_features(data.price, data.pv_fc)
    boosted = rs.boost_residual(y, jl, np.column_stack([curves_kw / 1000.0, jl.fillna(0).to_numpy(), gf]))
    sig = herd_signal(y, data, curves_kw, homes, W=W)
    on = np.nan_to_num(sig, nan=0.0)[_day_codes(y.index)] > threshold
    return pd.Series(np.where(on, boosted, jl), index=y.index), float(on.mean())


# --- step "settings": several fleets per family with different setting ranges -----------------
SETTINGS_VARIANTS = {
    "evcc_battery": [dict(batt_limit=r) for r in [(20.0, 50.0), (50.0, 80.0), (80.0, 110.0)]],
    "optimizer": [dict(wear=r) for r in [(5.0, 20.0), (20.0, 35.0), (35.0, 50.0)]],
    "ev_cheapest": [dict(arrive=a, depart=d) for a in [(16.0, 18.0), (18.0, 20.0), (20.0, 22.0)]
                    for d in [(5.5, 7.0), (7.0, 8.5)]],
    "ev_continuous": [dict(depart=d) for d in [(5.5, 6.5), (6.5, 7.5), (7.5, 8.5)]],
    "ev_limit": [dict(car_limit=r) for r in [(30.0, 60.0), (60.0, 90.0), (90.0, 120.0)]],
}


def build_settings_library(price: pd.Series, pv_fc_mw: pd.Series, n_per_fleet: int = 40, seed: int = 999) -> pd.DataFrame:
    """Original three curves + for every family several representative fleets, each with the
    library's own guesses except for ONE setting, which is restricted to a sub-range. The ranges
    together cover more than the herd uses, so nothing about the herd's true settings is built in."""
    house_kw = pd.Series(house_shape(price.index) * 4500 / 8766, index=price.index)
    cols = virtual_battery_responses(price, pv_fc_mw, None)[FAMILIES["original"]].copy()
    for fam, variants in SETTINGS_VARIANTS.items():
        for j, v in enumerate(variants):
            ranges = dict(LIBRARY_RANGES)
            ranges.update(v)
            cfg = ForeignConfig(n_devices=n_per_fleet, shares={fam: 1.0}, seed=seed + j, ranges=ranges)
            tag = "_".join(f"{k}{int(r[0]) if isinstance(r, tuple) else r}" for k, r in v.items())
            cols[f"{fam}__{tag}"] = simulate_foreign(price, house_kw, cfg, causal=True)[fam].to_numpy() * 1000 / n_per_fleet
    return cols


def build_daytype_library(lib: pd.DataFrame, temp: pd.Series) -> pd.DataFrame:
    """Step "daytype": each curve x workday, each curve x weekend/holiday, car curves x heating
    degrees (clip(16 - T, 0) / 10). All columns keep non-negative counts."""
    from . import realdata as rd
    weekend = (rd.day_type(lib.index).to_numpy() > 0)
    hdd = np.clip(16.0 - temp.reindex(lib.index).to_numpy(), 0, None) / 10.0
    out = {}
    for c in lib.columns:
        v = lib[c].to_numpy()
        out[f"{c}|workday"] = v * ~weekend
        out[f"{c}|weekend"] = v * weekend
        if c.startswith("ev_"):
            out[f"{c}|cold"] = v * hdd
    return pd.DataFrame(out, index=lib.index)


# --- step "kalman": recent days count more (exponential forgetting) ------------------------------
def joint_forecast_forgetting(y: pd.Series, data, extra: np.ndarray, tau_days: float, window: int = 112,
                              lag: int = 2, lam: float = 0.1) -> tuple[pd.Series, pd.DataFrame]:
    """Like realstudy.joint_forecast, but each training day is weighted exp(-age / tau_days).

    This is recursive least squares with a forgetting factor, i.e. a Kalman filter whose state
    (the counts and normal-forecast coefficients) follows a random walk: small tau = the state may
    change fast (quick adaptation, noisier); large tau = slow change (smooth, slower). The counts
    stay non-negative (same active-set rule as joint_forecast). Window: 112 days, so old days
    still help when tau is large."""
    Xn = rs.normal_features(y.index, data.pv_fc, data.temp)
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
        age = (d - lag) - day[train]
        sw = np.sqrt(np.exp(-age / tau_days))
        Xt_all, yt = X[train] * sw[:, None], yy[train] * sw
        active = np.ones(k_e, bool)
        for _ in range(k_e + 1):
            cols = np.r_[np.arange(k_n), k_n + np.flatnonzero(active)]
            Xt = Xt_all[:, cols]
            reg = np.zeros(len(cols)); reg[:k_n] = lam
            beta = np.linalg.solve(Xt.T @ Xt + np.diag(reg) + 1e-9 * np.eye(len(cols)), Xt.T @ yt)
            we = beta[k_n:]
            if np.all(we >= 0) or not active.any():
                break
            idx_act = np.flatnonzero(active)
            active[idx_act[np.argmin(we)]] = False
        w_full = np.zeros(k_e); w_full[np.flatnonzero(active)] = beta[k_n:]
        W[d] = w_full
        today = day == d
        fc[today] = X[today][:, cols] @ beta
    return pd.Series(fc, index=y.index), pd.DataFrame(W)


def ramp(index: pd.DatetimeIndex, start_day: int, end_day: int) -> np.ndarray:
    """Share of the full herd active: 0 before start_day, linear to 1 at end_day (jump if equal)."""
    day = _day_codes(index)
    if end_day <= start_day:
        return (day >= start_day).astype(float)
    return np.clip((day - start_day) / (end_day - start_day), 0, 1)


def recovery_days(err_abs: pd.Series, change_day: int, tol: float = 1.10) -> float:
    """NOT used in the results: it compares each model with its OWN settled level, so a model that
    settles lower looks slower. Study E reports MAE in fixed time windows instead.
    Days after `change_day` until the 7-day mean daily MAE is within `tol` of the model's own
    settled level (mean daily MAE on days change+120 .. change+240)."""
    day = _day_codes(err_abs.index)
    daily = pd.Series(err_abs.to_numpy()).groupby(day).mean()
    settled = daily.loc[change_day + 120: change_day + 240].mean()
    roll = daily.rolling(7).mean()
    after = roll.loc[change_day + 6:]
    ok = after[after <= tol * settled]
    return float(ok.index[0] - change_day) if len(ok) else float("nan")
