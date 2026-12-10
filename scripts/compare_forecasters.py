"""Compare forecasters on a mixed, hidden battery fleet (test bench with known truth).

Fleet: 1,000 homes with batteries: 30 % cheapest-N, 20 % threshold, 20 % staggered VPP,
30 % solar self-consumption; real prices, PV and load data, 1 Oct 2025 - 31 Oct 2026.
Scored over the 366 days from 31 Oct 2025.

Two studies (--study):
  battery    (Study A) the meter total is the batteries' grid effect only; the supplier is
             assumed to forecast household load and PV perfectly.
  household  (Study B) the meter total is household load - rooftop PV + battery effect + noise.
             Every forecaster starts from the supplier's normal forecast (known annual use x
             household shape, minus known kWp x day-ahead PV forecast) and models what is left.

Every forecaster sees only meter totals up to day D-2, day D's prices and the public
day-ahead PV forecast.

    python scripts/compare_forecasters.py --study battery
    python scripts/compare_forecasters.py --study household
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fleetcast.balancing import SpreadCurve, counterfactual_spread  # noqa: E402
from fleetcast.data import TZ, load_rebap, load_smard_day_ahead  # noqa: E402
from fleetcast.experiment import average_profile_forecast, persistence_forecast  # noqa: E402
from fleetcast.models import gbm_forecast, ridge_forecast, virtual_battery_forecast  # noqa: E402
from fleetcast.strategies import (STRATEGIES, EFFECTIVE_PV_GW, MixConfig, house_shape,  # noqa: E402
                                  simulate_mix, virtual_battery_responses)

RAW = ROOT / "data" / "raw"
NATIONAL, UNPLANNED = 100_000, 0.5


def meter_noise(index, n_devices: int, seed: int = 1) -> np.ndarray:
    """Household randomness on the portfolio total (MW): independent per quarter-hour
    (~0.35 kW per home, averaging out as sqrt(n)) plus a slow day-level component (±3 %)."""
    rng = np.random.default_rng(seed)
    white = rng.normal(0, 0.35 * np.sqrt(n_devices), len(index)) / 1000.0
    day = pd.factorize(index.tz_convert(TZ).normalize())[0]
    level = rng.normal(0, 0.03, day.max() + 1)[day] * n_devices * 4500 / 8766 / 1000.0
    return white + level


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--study", choices=["battery", "household"], default="battery")
    study = ap.parse_args().study

    m = pd.concat([load_smard_day_ahead(RAW / "smard_day_ahead.csv").rename("da"),
                   load_rebap(RAW / "rebap.csv").rename("rebap"),
                   load_rebap(RAW / "nrv_saldo.csv", value_col="Deutschland").rename("nrv")], axis=1, join="inner").dropna()
    f = pd.read_csv(RAW / "smard_forecast_vs_actual_15min.csv")
    f.index = pd.DatetimeIndex(pd.to_datetime(f.pop("utc_start"), utc=True))
    f = f * 4  # MWh per quarter-hour -> MW
    cfg = MixConfig()
    sim = simulate_mix(m["da"], f["pv_act"], f["load_act"], cfg)  # truth: actual PV
    resp = virtual_battery_responses(m["da"], f["pv_fc"], f["load_fc"])  # model: forecasts only
    battery = sim["total"]

    if study == "battery":
        y = battery
        base_fc = y * 0.0
    else:
        y = sim["house_mw"] - sim["pv_mw"] + battery + meter_noise(m.index, cfg.n_devices)
        pv_fc_per_kwp = (f["pv_fc"].reindex(m.index).interpolate().fillna(0.0) / (EFFECTIVE_PV_GW * 1000)).clip(lower=0)
        base_fc = (house_shape(m.index) * sim.attrs["total_kwh"] / 8766.0 / 1000.0
                   - pv_fc_per_kwp * sim.attrs["total_kwp"] / 1000.0)
    resid = y - base_fc  # what the forecasters have to explain

    vb, weights = virtual_battery_forecast(resid, resp)
    fc = {
        "blind (normal forecast only)": base_fc,
        "average (28 d)": base_fc + average_profile_forecast(resid),
        "persistence (2 d)": base_fc + persistence_forecast(resid, 2),
        "ridge (price features)": base_fc + ridge_forecast(resid, m["da"], f["pv_fc"]),
        "virtual battery": base_fc + vb,
        "oracle (batteries known)": base_fc + battery,
    }
    try:
        fc["gradient boosting (price features)"] = base_fc + gbm_forecast(resid, m["da"], f["pv_fc"])
    except ImportError:
        print("scikit-learn not installed: gradient-boosting baseline skipped (pip install scikit-learn)\n")

    day = m.index.tz_convert(TZ).normalize()
    keep = day >= day.min() + pd.Timedelta(days=30)
    years = keep.sum() / 96 / 365.25
    spread = m["rebap"] - m["da"]
    herd = counterfactual_spread(spread, m["nrv"], battery / cfg.n_devices * NATIONAL * UNPLANNED, SpreadCurve(m["nrv"], spread))

    rows = []
    for name, b in fc.items():
        err = (y - b)[keep]
        rows.append({
            "forecast": name,
            "mae_kw_per_home": err.abs().mean() / cfg.n_devices * 1000,
            "rmse_kw_per_home": np.sqrt((err ** 2).mean()) / cfg.n_devices * 1000,
            "eur_hist_rebap": (err * 0.25 * spread[keep]).sum() / years / cfg.n_devices,
            f"eur_{NATIONAL // 1000}k_herd": (err * 0.25 * herd[keep]).sum() / years / cfg.n_devices,
        })
    res = pd.DataFrame(rows).set_index("forecast")
    res["mae_vs_blind_pct"] = 100 * (res["mae_kw_per_home"] / res.iloc[0]["mae_kw_per_home"] - 1)
    pd.set_option("display.width", 200)
    label = "A: battery effect only" if study == "battery" else "B: household load - rooftop PV + batteries + noise"
    print(f"Study {label}. 1,000 homes. EUR per home per year, positive = cost.\n")
    print(res.round(2).to_string())
    vol = battery.clip(lower=0).sum() * 0.25 / (len(m) / 96 / 365.25) / cfg.n_devices
    print(f"\nBattery grid exchange (import side) per home: {vol:.2f} MWh/yr; per strategy (MWh/device/yr):")
    for s in STRATEGIES:
        n_s = round(cfg.n_devices * cfg.shares[s])
        print(f"  {s:17s} {sim[s].abs().sum() * 0.25 / (len(m) / 96 / 365.25) / max(n_s, 1):.2f}")

    w = weights.iloc[30:].mean()
    print("\nLearned weights (representative batteries) vs true devices per behaviour:")
    print(pd.DataFrame({"learned_weight": w.round(0), "true_devices": (pd.Series(cfg.shares) * cfg.n_devices).round(0)}).to_string())

    held = []
    for s_out in STRATEGIES:
        vb_h, _ = virtual_battery_forecast(resid, resp.drop(columns=s_out))
        held.append({"behaviour missing from model": s_out,
                     "mae_kw_per_home": (y - base_fc - vb_h)[keep].abs().mean() / cfg.n_devices * 1000})
    held = pd.DataFrame(held)
    print("\nHeld-out behaviour (model lacks one of the four virtual batteries):")
    print(held.round(3).to_string(index=False))

    out = ROOT / "outputs"
    res.to_csv(out / f"compare_forecasters_{study}.csv")
    held.to_csv(out / f"compare_forecasters_heldout_{study}.csv", index=False)
    weights.to_csv(out / f"virtual_battery_weights_{study}.csv", index=False)
    print(f"\nSaved outputs/compare_forecasters_{study}.csv (+ _heldout_, virtual_battery_weights_)")


if __name__ == "__main__":
    main()
