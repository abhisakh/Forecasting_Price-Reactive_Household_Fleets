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

import numpy as np
import pandas as pd

from .foreign import ForeignConfig, simulate_foreign
from .library import FAMILIES, LIBRARY_RANGES
from .models import _day_codes
from .strategies import house_shape, virtual_battery_responses
from . import realstudy as rs

GATE_KW_PER_HOME = 0.01  # herd signal needed before boosting is allowed (about 1/4 of the baseline MAE)


def herd_signal(y: pd.Series, data, curves_kw: np.ndarray, homes: int, lag: int = 2, window: int = 28):
    """Per day: mean |fitted herd| (kW per home) in the training window of the joint virtual battery.
    Uses the same daily refits as rs.joint_forecast (weights known on day D from data up to D-2)."""
    _, W = rs.joint_forecast(y, data, curves_kw / 1000.0, nonneg=True)
    day = _day_codes(y.index)
    herd = np.zeros(len(y))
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
    jl, _ = rs.joint_forecast(y, data, curves_kw / 1000.0, nonneg=True)
    gf = gbm_features(data.price, data.pv_fc)
    boosted = rs.boost_residual(y, jl, np.column_stack([curves_kw / 1000.0, jl.fillna(0).to_numpy(), gf]))
    sig = herd_signal(y, data, curves_kw, homes)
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
