# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fleetcast.data import check_quarter_hours, localize_berlin, synthetic_market, to_number  # noqa: E402
from fleetcast.settlement import imbalance_cost  # noqa: E402
from fleetcast.simulator import FleetConfig, simulate_cheapest_n  # noqa: E402


def test_german_numbers():
    s = to_number(pd.Series(["1.234,56", "-12,5", "-", "0"]))
    assert s.iloc[0] == 1234.56 and s.iloc[1] == -12.5 and np.isnan(s.iloc[2]) and s.iloc[3] == 0


def test_dst_days_have_valid_quarter_hours():
    # 2025-10-26 is the autumn switch (100 quarter-hours), 2026-03-29 the spring one (92)
    for day, expected in (("2025-10-26", 100), ("2026-03-29", 92)):
        local = pd.date_range(day, periods=2, freq="D", tz="Europe/Berlin")
        idx = pd.date_range(local[0], local[1], freq="15min", inclusive="left")
        s = pd.Series(1.0, index=idx.tz_convert("UTC"))
        assert len(s) == expected
        assert check_quarter_hours(s).empty


def test_localize_with_timezone_labels():
    naive = pd.Series(["2025-10-26 02:00", "2025-10-26 02:00"])
    utc = localize_berlin(naive, pd.Series(["CEST", "CET"]))
    assert (utc[1] - utc[0]) == pd.Timedelta(hours=1)


def test_settlement_sign():
    idx = pd.date_range("2026-01-01", periods=2, freq="15min", tz="UTC")
    actual, bought = pd.Series([10.0, 0.0], idx), pd.Series([0.0, 10.0], idx)
    da, rebap = pd.Series([50.0, 50.0], idx), pd.Series([150.0, 150.0], idx)
    cost = imbalance_cost(actual, bought, da, rebap)
    assert cost.iloc[0] == 10 * 0.25 * 100  # short while reBAP is high: pay
    assert cost.iloc[1] == -10 * 0.25 * 100  # long while reBAP is high: earn


def test_battery_limits_hold():
    market = synthetic_market(days=10)
    cfg = FleetConfig(n_devices=50)
    sim = simulate_cheapest_n(market["da"], cfg)
    assert sim["mean_soc"].between(0, 1).all()
    assert sim["fleet_mw"].abs().max() <= cfg.n_devices * cfg.power_kw[1] / 1000 + 1e-9


def test_fleet_is_energy_neutral():
    market = synthetic_market(days=30)
    sim = simulate_cheapest_n(market["da"], FleetConfig(n_devices=200))
    e_in = sim["fleet_mw"].clip(lower=0).sum()
    e_out = -sim["fleet_mw"].clip(upper=0).sum()
    eta = FleetConfig().efficiency_one_way
    assert abs(e_out - e_in * eta**2) / e_in < 0.05  # out = in x round-trip, within 5 %


def test_every_device_cycles_fully():
    # Per device, not fleet average: each battery should reach (nearly) full most days.
    # The first simulator drew charge and sell slots independently, so many devices could
    # never fill up; their typical daily peak stayed far below full while the fleet
    # average and the aggregate energy balance still looked fine.
    market = synthetic_market(days=40)
    _, peaks = simulate_cheapest_n(market["da"], FleetConfig(n_devices=300), return_device_peaks=True)
    typical_peak = np.median(peaks[5:], axis=0)  # per device, skip the first days
    assert np.quantile(typical_peak, 0.10) > 0.9


def test_spread_curve_keeps_step_at_zero():
    from fleetcast.balancing import SpreadCurve
    rng = np.random.default_rng(0)
    nrv = pd.Series(rng.normal(0, 400, 20000))
    spread = np.where(nrv < 0, -20.0, 10.0) + 0.05 * nrv + rng.normal(0, 5, 20000)
    c = SpreadCurve(nrv, pd.Series(spread))
    lo, hi = c([-1.0, 1.0])
    assert hi - lo > 25  # the 30 EUR/MWh step survives


def test_nnls_small_recovers_nonnegative_weights():
    from fleetcast.models import nnls_small
    rng = np.random.default_rng(1)
    A = rng.normal(size=(500, 4))
    w_true = np.array([2.0, 0.0, 1.5, 0.5])
    w = nnls_small(A, A @ w_true + rng.normal(0, 0.01, 500))
    assert np.all(w >= 0) and np.allclose(w, w_true, atol=0.05)


def test_mixed_fleet_total_is_sum_of_strategies():
    from fleetcast.strategies import STRATEGIES, MixConfig, simulate_mix
    market = synthetic_market(days=5)
    idx = market.index
    pv = pd.Series(np.clip(np.sin((idx.hour - 6) / 12 * np.pi), 0, None) * 40000, index=idx)
    load = pd.Series(50000.0, index=idx)
    sim = simulate_mix(market["da"], pv, load, MixConfig(n_devices=40))
    assert np.allclose(sim["total"], sim[list(STRATEGIES)].sum(axis=1))
    assert sim["self_consumption"].abs().sum() > 0


def _no_lookahead(forecast_fn):
    """Forecasts for days before the cut must not change when later data is removed."""
    market = synthetic_market(days=60)
    idx = market.index
    rng = np.random.default_rng(3)
    y = pd.Series(rng.normal(0, 1, len(idx)), index=idx)
    ramp = np.linspace(1.0, 2.0, len(idx))  # PV grows over time, so its maximum lies after the cut
    pv = pd.Series(np.clip(np.sin((idx.hour - 6) / 12 * np.pi), 0, None) * 30000 * ramp, index=idx)
    local_day = idx.tz_convert("Europe/Berlin").normalize()
    cut = idx[local_day == local_day.unique()[40]][0]  # cut at local midnight, not mid-day
    full = forecast_fn(y, market["da"], pv)
    part = forecast_fn(y[idx < cut], market["da"][idx < cut], pv[idx < cut])
    assert np.allclose(full[idx < cut].to_numpy(), part.to_numpy(), atol=1e-9)


def test_ridge_has_no_lookahead():
    from fleetcast.models import ridge_forecast
    _no_lookahead(lambda y, p, pv: ridge_forecast(y, p, pv))


def test_virtual_battery_has_no_lookahead():
    from fleetcast.models import virtual_battery_forecast
    from fleetcast.strategies import virtual_battery_responses
    _no_lookahead(lambda y, p, pv: virtual_battery_forecast(y, virtual_battery_responses(p, pv, None))[0])


def test_missing_day_is_reported():
    s = pd.Series(1.0, index=pd.date_range("2026-01-01", "2026-01-04", freq="15min", tz="UTC", inclusive="left"))
    s = s[s.index.tz_convert("Europe/Berlin").day != 2]
    assert (check_quarter_hours(s)["issue"].str.contains("missing day")).any()


def test_hybrid_has_no_lookahead():
    try:
        import sklearn  # noqa: F401
    except ImportError:
        return  # optional dependency; runs on machines with scikit-learn
    from fleetcast.models import hybrid_forecast
    from fleetcast.strategies import virtual_battery_responses
    for v in ("curves", "full"):
        _no_lookahead(lambda y, p, pv, v=v: hybrid_forecast(y, virtual_battery_responses(p, pv, None), p, pv, v))


def _real_like(y, p, pv):
    """A RealData stand-in for Study C machinery on synthetic series."""
    from fleetcast.realstudy import PRICE_STRATEGIES, RealData
    from fleetcast.strategies import virtual_battery_responses
    temp = pd.Series(10 + 5 * np.sin(np.arange(len(y)) / 96 * 2 * np.pi / 30), index=y.index)
    resp = virtual_battery_responses(p, pv, None)[list(PRICE_STRATEGIES)]
    return RealData(y, 100, p, pv, temp, resp, 0.0, 0.0)


def test_study_c_joint_models_have_no_lookahead():
    from fleetcast.realstudy import joint_forecast, normal_forecast

    def joint_vb(y, p, pv):
        d = _real_like(y, p, pv)
        return joint_forecast(y, d, d.responses.to_numpy() / 1000.0, nonneg=True)[0].fillna(0.0)

    _no_lookahead(lambda y, p, pv: normal_forecast(y, _real_like(y, p, pv)).fillna(0.0))
    _no_lookahead(joint_vb)


def test_joint_virtual_battery_recovers_herd_on_top_of_routine():
    """Routine load + a herd of 50 representative batteries: weights must come back near 50."""
    from fleetcast.realstudy import joint_forecast
    market = synthetic_market(days=70)
    idx = market.index
    pv = pd.Series(np.clip(np.sin((idx.hour - 6) / 12 * np.pi), 0, None) * 30000, index=idx)
    routine = pd.Series(0.3 + 0.1 * np.sin(idx.hour / 24 * 2 * np.pi), index=idx)
    d = _real_like(routine, market["da"], pv)
    y = routine + (d.responses * [20, 15, 15]).sum(axis=1) / 1000.0
    d.y_real = y
    _, W = joint_forecast(y, d, d.responses.to_numpy() / 1000.0, nonneg=True)
    assert abs(W.iloc[-5:].to_numpy().sum(axis=1).mean() - 50) < 5


def test_price_layer_loses_energy_each_cycle():
    """Simulated price-steered batteries: exports = imports x round-trip efficiency (not lossless)."""
    from fleetcast.strategies import MixConfig, simulate_mix
    from fleetcast.realstudy import PRICE_SHARES
    market = synthetic_market(days=30)
    pv = pd.Series(0.0, index=market.index)
    cfg = MixConfig(n_devices=60, shares=PRICE_SHARES)
    tot = simulate_mix(market["da"], pv, None, cfg)["total"]
    e_in, e_out = tot.clip(lower=0).sum(), -tot.clip(upper=0).sum()
    assert e_in > e_out and abs(e_out / e_in - cfg.efficiency_one_way ** 2) < 0.03


def test_behaviour_library_has_no_lookahead():
    """Library curves for days before a cut must not change when later prices are removed
    (cars plugged in on day D may not use day D+1's prices in a forecast curve)."""
    from fleetcast.library import build_fleet_library, build_library
    market = synthetic_market(days=20)
    idx = market.index
    pv = pd.Series(0.0, index=idx)
    local_day = idx.tz_convert("Europe/Berlin").normalize()
    cut = idx[local_day == local_day.unique()[12]][0]
    for build in (lambda p, v: build_library(p, v, grid=True), lambda p, v: build_fleet_library(p, v, n_per_family=8)):
        full = build(market["da"], pv)
        part = build(market["da"][idx < cut], pv[idx < cut])
        assert np.allclose(full[idx < cut].to_numpy(), part.to_numpy(), atol=1e-9)


def test_the_device_size_is_a_parameter_and_the_default_is_unchanged():
    """Step 28: a market with different battery devices must be modelled with its own.

    The MCS register gives the real UK household battery as 6.9 kWh / 3.68 kW at the
    median, against the German assumption of 10 kWh / 5 kW. The default call must still
    reproduce the German library exactly, or every earlier study moves."""
    from fleetcast.library import LIBRARY_RANGES, build_fleet_library
    market = synthetic_market(days=20)
    idx = market.index
    pv = pd.Series(0.0, index=idx)

    default = build_fleet_library(market["da"], pv, n_per_family=8)
    calibrated = build_fleet_library(market["da"], pv, n_per_family=8, cap_kwh=6.9, pmax_kw=3.68)

    # the default is the German assumption, and it lands on the library's own ranges
    assert LIBRARY_RANGES["cap"] == (10.0 * 0.9, 10.0 * 1.1)
    assert LIBRARY_RANGES["pmax"] == (5.0 * 0.9, 5.0 * 1.1)

    # the battery families scale with the device, the EV families do not
    for fam in ("cheapest_n", "threshold", "batt_fleet", "optimizer_fleet"):
        # a fleet family's peak is the average device's grid exchange, which can sit a
        # little above the device's pmax; what matters is that it scales with the device
        ratio = calibrated[fam].max() / default[fam].max()
        assert 0.68 < ratio < 0.78, f"{fam} must scale with the device: {ratio:.3f}"
    for fam in ("ev_cheapest_fleet", "ev_continuous_fleet", "ev_limit_fleet"):
        assert np.allclose(default[fam].to_numpy(), calibrated[fam].to_numpy()), \
            f"{fam} is an EV charger, not a battery: the device size must not move it"


def test_the_flat_rate_family_is_price_independent_and_opt_in():
    """Step 29: a flat-rate charger follows the tariff's clock, not the price.

    The family must be OPT-IN (so the pinned German numbers do not move) and must not
    change its shape when the prices change - that is what makes it the baseline the
    detector has to see through rather than a price-aware curve in disguise.
    """
    from fleetcast.foreign import FOREIGN, OPTIONAL, ForeignConfig, simulate_foreign
    from fleetcast.library import build_fleet_library
    market = synthetic_market(days=20)
    idx = market.index
    pv = pd.Series(0.0, index=idx)

    # opt-in: the default herd and the default library are unchanged
    assert "flat_night" not in FOREIGN, "the default herd must not change"
    assert "flat_night" in OPTIONAL, "the family must be opt-in"
    default_herd = simulate_foreign(market["da"], pd.Series(0.3, index=idx),
                                    ForeignConfig(n_devices=8))
    assert list(default_herd.columns) == list(FOREIGN) + ["total"]

    base = build_fleet_library(market["da"], pv, n_per_family=8)
    with_flat = build_fleet_library(market["da"], pv, n_per_family=8, flat_rate=True)
    assert "flat_rate_fleet" in with_flat.columns
    assert list(base.columns) == list(with_flat.columns)[:-1]
    for c in base.columns:
        assert np.array_equal(base[c].to_numpy(), with_flat[c].to_numpy()), \
            f"{c} must not change when the flat-rate family is added"

    # the flat-rate family must be the same curve whatever the prices are - a DIFFERENT
    # price path (a different shape, not just a different level: `cheapest_n` ranks the
    # slots and so is invariant to a constant shift)
    other_market = synthetic_market(days=20, seed=3)
    other = other_market["da"].reindex(idx)
    a = build_fleet_library(market["da"], pv, n_per_family=8, flat_rate=True)["flat_rate_fleet"]
    b = build_fleet_library(other, pv, n_per_family=8, flat_rate=True)["flat_rate_fleet"]
    assert np.allclose(a.to_numpy(), b.to_numpy()), \
        "the flat-rate family must not depend on the price"

    # and the price-following families must depend on it
    ca = build_fleet_library(market["da"], pv, n_per_family=8)["cheapest_n"]
    cb = build_fleet_library(other, pv, n_per_family=8)["cheapest_n"]
    assert not np.allclose(ca.to_numpy(), cb.to_numpy()), \
        "the price-following families must depend on the price"


def test_the_market_timezone_is_a_parameter():
    """A family that follows a FIXED CLOCK depends on the market's local time."""
    from fleetcast.foreign import ForeignConfig, simulate_foreign
    market = synthetic_market(days=6)
    idx = market.index
    hk = pd.Series(0.3, index=idx)
    berlin = simulate_foreign(market["da"], hk,
                              ForeignConfig(n_devices=8, shares={"flat_night": 1.0},
                                            tz="Europe/Berlin"))["flat_night"]
    london = simulate_foreign(market["da"], hk,
                              ForeignConfig(n_devices=8, shares={"flat_night": 1.0},
                                            tz="Europe/London"))["flat_night"]
    assert not np.allclose(berlin.to_numpy(), london.to_numpy()), \
        "the fixed window must be placed in the market's own local time"


def test_settings_library_has_no_lookahead():
    """Study E settings library: curves before a cut do not change when later prices are removed."""
    from fleetcast.improvements import build_settings_library
    market = synthetic_market(days=16)
    idx = market.index
    pv = pd.Series(0.0, index=idx)
    local_day = idx.tz_convert("Europe/Berlin").normalize()
    cut = idx[local_day == local_day.unique()[10]][0]
    full = build_settings_library(market["da"], pv, n_per_fleet=4)
    part = build_settings_library(market["da"][idx < cut], pv[idx < cut], n_per_fleet=4)
    assert np.allclose(full[idx < cut].to_numpy(), part.to_numpy(), atol=1e-9)
