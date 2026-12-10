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
