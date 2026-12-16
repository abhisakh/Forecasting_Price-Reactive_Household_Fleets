"""A same-day look-ahead probe: the truncation test cannot see one.

The existing no-look-ahead tests (test_core.py) all use the same pattern:
cut the series at day D, forecast, and require the EARLIER forecasts to be
unchanged. That pattern cannot detect a feature that uses day D's own data,
because removing the data AFTER D leaves day D intact. A same-day leak
survives it.

This is not hypothetical: the sibling project
(Trading_Battery_Fleet_Flexibility) had exactly this defect -- a previous
quarter-hour's price and "today's price vs yesterday's mean" among the
features -- and its GBM MAE fell from 21.81 to 7.48 EUR/MWh when the leak
was removed.

The property checked here is behavioural and direct:

    change day D's prices -> day D's forecast must not move.

A forecast for day D may use day D's PUBLIC price (it is published the
evening before), so what must not move is the forecast when the price
CHANGES: the forecast is a function of the price, and that is fine. What
must not happen is the forecast depending on day D's realised LOAD or on a
statistic computed over the series including day D.

So the probe is split:
  A. the forecast for day D must not change when day D's realised load
     changes (it may use the price, never the load);
  B. a feature computed from the series must not change when the series is
     truncated before day D -- the original guarantee, kept here as the
     complement.

Run: python -m pytest tests -q
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

TZ = "Europe/Berlin"


def _market(days: int = 45):
    """Synthetic market with a realistic daily shape and a daily spread."""
    from fleetcast.data import synthetic_market
    return synthetic_market(days=days)


def _changed_day(index: pd.DatetimeIndex, day_number: int = 30) -> np.ndarray:
    """Boolean mask of the quarter-hours of one local day."""
    local_day = index.tz_convert(TZ).normalize()
    target = local_day.unique()[day_number]
    return np.asarray(local_day == target)


def test_ridge_forecast_does_not_use_the_day_it_predicts():
    """A. Change day D's realised LOAD: day D's forecast must not move."""
    from fleetcast.models import ridge_forecast

    market = _market()
    idx = market.index
    total = pd.Series(0.3 + 0.1 * np.sin(idx.hour / 24 * 2 * np.pi), index=idx)
    pv = pd.Series(np.clip(np.sin((idx.hour - 6) / 12 * np.pi), 0, None) * 30000, index=idx)

    mask = _changed_day(idx)
    altered = total.copy()
    altered.iloc[mask] = altered.iloc[mask] + 5.0     # a wild change on day D

    full = ridge_forecast(total, market["da"], pv)
    part = ridge_forecast(altered, market["da"], pv)

    assert np.allclose(full.to_numpy()[mask], part.to_numpy()[mask], atol=1e-9), (
        "the ridge forecast for day D changed when day D's realised load "
        "changed: it is reading the day it is asked to predict")


def test_virtual_battery_forecast_does_not_use_the_day_it_predicts():
    """A, for the non-negative virtual battery: the recommended model."""
    from fleetcast.models import virtual_battery_forecast
    from fleetcast.strategies import virtual_battery_responses

    market = _market()
    idx = market.index
    total = pd.Series(0.3 + 0.1 * np.sin(idx.hour / 24 * 2 * np.pi), index=idx)
    pv = pd.Series(np.clip(np.sin((idx.hour - 6) / 12 * np.pi), 0, None) * 30000, index=idx)
    resp = virtual_battery_responses(market["da"], pv, None)

    mask = _changed_day(idx)
    altered = total.copy()
    altered.iloc[mask] = altered.iloc[mask] + 5.0

    a = virtual_battery_forecast(total, resp)[0].to_numpy()[mask]
    b = virtual_battery_forecast(altered, resp)[0].to_numpy()[mask]
    assert np.allclose(a, b, atol=1e-9), (
        "the virtual battery forecast for day D changed when day D's realised "
        "load changed")


def test_the_normal_forecast_does_not_use_the_day_it_predicts():
    """A, for Study C's supplier-side normal forecast (the joint model)."""
    from fleetcast.realstudy import RealData, normal_forecast
    from fleetcast.strategies import virtual_battery_responses

    market = _market()
    idx = market.index
    total = pd.Series(0.3 + 0.1 * np.sin(idx.hour / 24 * 2 * np.pi), index=idx)
    pv = pd.Series(np.clip(np.sin((idx.hour - 6) / 12 * np.pi), 0, None) * 30000, index=idx)
    temp = pd.Series(10 + 5 * np.sin(np.arange(len(idx)) / 96 * 2 * np.pi / 30), index=idx)
    resp = virtual_battery_responses(market["da"], pv, None)

    def make_data(y: pd.Series) -> RealData:
        return RealData(y, 100, market["da"], pv, temp, resp, 0.0, 0.0)

    mask = _changed_day(idx)
    altered = total.copy()
    altered.iloc[mask] = altered.iloc[mask] + 5.0

    a = normal_forecast(total, make_data(total)).fillna(0.0).to_numpy()[mask]
    b = normal_forecast(altered, make_data(altered)).fillna(0.0).to_numpy()[mask]
    assert np.allclose(a, b, atol=1e-9), (
        "the normal forecast for day D changed when day D's realised load "
        "changed: it is reading the day it is asked to predict")


def test_a_feature_may_use_the_day_price_but_not_a_series_statistic():
    """The complement: a same-day leak in the FEATURES, not in the target.

    `ridge_features` builds 'the price relative to that day's mean'. That is
    legitimate -- the day-ahead price for day D is published the evening
    before -- but only because the mean is of the DAY's OWN prices, not of
    the whole series. If the normaliser were a whole-series statistic, every
    historical feature would depend on the future.

    The check: truncating the series must not change the features before the
    cut. This is the property a whole-series normaliser breaks.
    """
    from fleetcast.models import ridge_features

    market = _market()
    idx = market.index
    pv = pd.Series(np.clip(np.sin((idx.hour - 6) / 12 * np.pi), 0, None) * 30000, index=idx)

    local_day = idx.tz_convert(TZ).normalize()
    cut = idx[local_day == local_day.unique()[30]][0]

    full = ridge_features(market["da"], pv)
    part = ridge_features(market["da"][idx < cut], pv[idx < cut])
    n = len(part)
    assert np.allclose(full[:n], part, atol=1e-9), (
        "the ridge features before the cut changed when the series was "
        "truncated: a feature depends on the whole series")


def test_the_pv_normaliser_is_a_fixed_constant_not_a_series_statistic():
    """The specific defence: PV_SCALE_MW is a constant, not max(pv)."""
    from fleetcast.models import PV_SCALE_MW, ridge_features

    market = _market()
    idx = market.index
    pv = pd.Series(np.clip(np.sin((idx.hour - 6) / 12 * np.pi), 0, None) * 30000, index=idx)

    # scale the PV series by 10: the feature must NOT scale with it
    a = ridge_features(market["da"], pv)
    b = ridge_features(market["da"], pv * 10)
    pv_columns = [i for i in range(a.shape[1])
                  if not np.allclose(a[:, i], b[:, i])]
    # the only columns that may move are the ones that contain the PV value
    # itself (and its interaction with the price rank); a NORMALISER would
    # change the scale of a column that should be scale-free
    assert len(pv_columns) <= 2, (
        f"{len(pv_columns)} columns changed when the PV series was scaled by "
        f"10: the PV normaliser is a statistic of the series")
    assert PV_SCALE_MW == 60_000.0, (
        "PV_SCALE_MW is no longer the fixed constant; a series statistic "
        "would make every historical feature depend on the future")
