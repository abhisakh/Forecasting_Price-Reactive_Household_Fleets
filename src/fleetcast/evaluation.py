"""Shared machinery for the forecaster studies (Study A, Study B, and future ones).

A study only has to say what the supplier's meters show (`y`) and what the supplier's
normal forecast is (`base_fc`); everything else is common:

    ctx = load_context()                      # real market data + simulated mixed fleet
    study = Study(name, y, base_fc, ...)      # built by the study script
    results = run_study(ctx, study)           # forecasters, scores, held-out test, files

Forecasters (all see only totals up to D-2, day-D prices and the day-ahead PV forecast):
blind, 28-day average, 2-day persistence, ridge, virtual battery, oracle, and, if scikit-learn
is installed, gradient boosting and the two hybrids (A: curves only, B: curves + raw features).
Scores: MAE and RMSE per home, share of the reducible error removed, and settlement in EUR per
home per year at historical reBAP and with a national herd of 100,000 batteries (50 % unplanned).
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .balancing import SpreadCurve, counterfactual_spread
from .data import TZ, load_rebap, load_smard_day_ahead
from .experiment import average_profile_forecast, persistence_forecast
from .models import gbm_forecast, hybrid_forecast, ridge_forecast, virtual_battery_forecast
from .strategies import STRATEGIES, MixConfig, simulate_mix, virtual_battery_responses

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
NATIONAL, UNPLANNED = 100_000, 0.5
WARMUP_DAYS = 30


@dataclass
class Context:
    market: pd.DataFrame          # da, rebap, nrv (real)
    smard: pd.DataFrame           # pv_act, pv_fc, load_act, load_fc ... in MW (real)
    cfg: MixConfig
    sim: pd.DataFrame             # per-strategy battery MW, total, house_mw, pv_mw (simulated truth)
    responses: pd.DataFrame       # virtual-battery curves from public inputs only


@dataclass
class Study:
    name: str                     # e.g. "study_a"
    title: str
    y: pd.Series                  # what the supplier's meters show (MW)
    base_fc: pd.Series            # the supplier's normal forecast (MW); forecasters model y - base_fc
    notes: list[str] = field(default_factory=list)


def load_context(cfg: MixConfig | None = None) -> Context:
    cfg = cfg or MixConfig()
    market = pd.concat([load_smard_day_ahead(RAW / "smard_day_ahead.csv").rename("da"),
                        load_rebap(RAW / "rebap.csv").rename("rebap"),
                        load_rebap(RAW / "nrv_saldo.csv", value_col="Deutschland").rename("nrv")],
                       axis=1, join="inner").dropna()
    f = pd.read_csv(RAW / "smard_forecast_vs_actual_15min.csv")
    f.index = pd.DatetimeIndex(pd.to_datetime(f.pop("utc_start"), utc=True))
    f = f * 4  # MWh per quarter-hour -> MW
    sim = simulate_mix(market["da"], f["pv_act"], f["load_act"], cfg)  # truth uses actual PV
    resp = virtual_battery_responses(market["da"], f["pv_fc"], f["load_fc"])  # model: forecasts only
    return Context(market, f, cfg, sim, resp)


def forecasters(ctx: Context, resid: pd.Series, responses: pd.DataFrame | None = None) -> dict[str, pd.Series]:
    """All forecasts of the residual (y - base_fc). Optional ones are skipped without scikit-learn."""
    resp = ctx.responses if responses is None else responses
    da, pv_fc = ctx.market["da"], ctx.smard["pv_fc"]
    out = {
        "average (28 d)": average_profile_forecast(resid),
        "persistence (2 d)": persistence_forecast(resid, 2),
        "ridge (price features)": ridge_forecast(resid, da, pv_fc),
        "virtual battery": virtual_battery_forecast(resid, resp)[0],
    }
    try:
        out["gradient boosting (price features)"] = gbm_forecast(resid, da, pv_fc)
        out["hybrid A: VB + GBM on curves only"] = hybrid_forecast(resid, resp, da, pv_fc, "curves")
        out["hybrid B: VB + GBM on curves + raw features"] = hybrid_forecast(resid, resp, da, pv_fc, "full")
    except ImportError:
        print("scikit-learn not installed: gradient boosting and hybrids skipped (pip install scikit-learn)")
    return out


def run_study(ctx: Context, study: Study, heldout: bool = True) -> dict[str, pd.DataFrame]:
    m, cfg, battery = ctx.market, ctx.cfg, ctx.sim["total"]
    y, base_fc = study.y, study.base_fc
    resid = y - base_fc
    fc = {"blind (normal forecast only)": base_fc}
    fc.update({k: base_fc + v for k, v in forecasters(ctx, resid).items()})
    fc["oracle (batteries known)"] = base_fc + battery

    day = m.index.tz_convert(TZ).normalize()
    keep = day >= day.min() + pd.Timedelta(days=WARMUP_DAYS)
    years = keep.sum() / 96 / 365.25
    spread = m["rebap"] - m["da"]
    herd = counterfactual_spread(spread, m["nrv"], battery / cfg.n_devices * NATIONAL * UNPLANNED,
                                 SpreadCurve(m["nrv"], spread))
    rows = []
    for name, b in fc.items():
        err = (y - b)[keep]
        rows.append({"forecast": name,
                     "mae_kw_per_home": err.abs().mean() / cfg.n_devices * 1000,
                     "rmse_kw_per_home": np.sqrt((err ** 2).mean()) / cfg.n_devices * 1000,
                     "eur_hist_rebap": (err * 0.25 * spread[keep]).sum() / years / cfg.n_devices,
                     f"eur_{NATIONAL // 1000}k_herd": (err * 0.25 * herd[keep]).sum() / years / cfg.n_devices})
    res = pd.DataFrame(rows).set_index("forecast")
    blind, oracle = res.iloc[0]["mae_kw_per_home"], res.loc["oracle (batteries known)", "mae_kw_per_home"]
    res["mae_vs_blind_pct"] = 100 * (res["mae_kw_per_home"] / blind - 1)
    res["pct_of_reducible_error_removed"] = 100 * (blind - res["mae_kw_per_home"]) / (blind - oracle)

    _, weights = virtual_battery_forecast(resid, ctx.responses)
    mix = pd.DataFrame({"learned_weight": weights.iloc[WARMUP_DAYS:].mean().round(0),
                        "true_devices": (pd.Series(cfg.shares) * cfg.n_devices).round(0)})
    out = {"results": res, "mix": mix, "weights": weights}

    if heldout:
        rows = []
        for s_out in STRATEGIES:
            r_h = ctx.responses.drop(columns=s_out)
            row = {"behaviour missing from model": s_out,
                   "virtual_battery": (resid - virtual_battery_forecast(resid, r_h)[0])[keep].abs().mean() / cfg.n_devices * 1000}
            try:
                for v, lab in (("curves", "hybrid_A_curves"), ("full", "hybrid_B_full")):
                    h = hybrid_forecast(resid, r_h, m["da"], ctx.smard["pv_fc"], v)
                    row[lab] = (resid - h)[keep].abs().mean() / cfg.n_devices * 1000
            except ImportError:
                pass
            rows.append(row)
        out["heldout"] = pd.DataFrame(rows)
    return out


def report_and_save(study: Study, out: dict[str, pd.DataFrame]) -> None:
    pd.set_option("display.width", 200)
    print(f"{study.title}\n1,000 homes; EUR per home per year, positive = cost.\n")
    print(out["results"].round(3).to_string())
    for n in study.notes:
        print(n)
    print("\nLearned mix (representative batteries) vs true devices per behaviour:")
    print(out["mix"].to_string())
    if "heldout" in out:
        print("\nHeld-out behaviour (one virtual battery removed from the model), MAE kW per home:")
        print(out["heldout"].round(3).to_string(index=False))
    folder = ROOT / "outputs" / study.name
    folder.mkdir(parents=True, exist_ok=True)
    out["results"].to_csv(folder / "results.csv")
    out["mix"].to_csv(folder / "learned_mix.csv")
    out["weights"].to_csv(folder / "virtual_battery_weights_per_day.csv", index=False)
    if "heldout" in out:
        out["heldout"].to_csv(folder / "heldout.csv", index=False)
    print(f"\nSaved to outputs/{study.name}/ (results.csv, learned_mix.csv, heldout.csv, virtual_battery_weights_per_day.csv)")
