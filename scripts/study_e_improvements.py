"""Study E - stepwise improvements to the learning, each measured on its own.

Every step changes ONE thing against the same baseline and the same tests, so the steps are
independent and their effects can be compared later (ledger in docs/STUDIES.md):

  baseline   Study D: joint virtual battery with the fleet library (8 curves, library's own
             guessed settings) and the same + gradient boosting (hybrid B)
  --step gating     boosting only on days where the virtual battery sees a herd
  --step settings   several fleets per family covering different settings: settings are learned
  --step kalman     exponential forgetting (Kalman filter with random-walk counts), tau = 7 and
                    21 days, vs the flat 56-day window. Extra tests: foreign_jump (the foreign herd
                    switches on at full size, 30 % of homes, on day 365) and foreign_ramp (it grows
                    from 0 to 30 % between day 300 and day 420). Reported: MAE, and MAE in time
                    windows after the change (days 0-6, 7-20, 21-59, settled 120-240);
                    gradient boosting (weekly refit, 56 days) is the generic ML comparison.
  --step combined   the steps that helped, together: settings library (21 curves) + gated boosting.
                    Compared with the baseline, each step alone, and always-boosted; also on the
                    sudden-jump herd (foreign_jump) to check adaptation is kept.
  --step daytype    separate counts for workdays and weekends/holidays, car counts that grow when
                    cold. Extra test "foreign_daytype_herd": the foreign herd, but its cars plug in
                    on 50 % of weekend nights instead of 70 % and need up to 40 % more energy in
                    winter. That herd is CONSTRUCTED to contain the effect; its result shows whether
                    the step can learn it, not whether the effect is real.

Tests (real FeederBW feeders, Apr 2023 - Mar 2025): placebo (no herd), own_herd (Study C herd,
30 % of homes), foreign_herd (Study D herd, 30 % of homes, evcc/EMHASS rules, random settings).
Score: MAE kW per home and the share of the normal forecast's herd cost removed.

Run
    python scripts/study_e_improvements.py --step gating      (needs scikit-learn)
    python scripts/study_e_improvements.py --step settings
    add --only placebo|own_herd|foreign_herd for one test (preview, nothing saved)
Outputs
    outputs/study_e/<step>_results.csv
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fleetcast import improvements as imp  # noqa: E402
from fleetcast import realstudy as rs  # noqa: E402
from fleetcast.foreign import ForeignConfig, simulate_foreign  # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402
from fleetcast.models import _day_codes, gbm_features  # noqa: E402


def main() -> None:
    step = sys.argv[sys.argv.index("--step") + 1]
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    data = rs.load_real()
    lib = build_fleet_library(data.price, data.pv_fc)
    home_kw = (data.y_real / data.homes * 1000).clip(lower=0)
    base_real = rs.normal_forecast(data.y_real, data)
    keep = (_day_codes(data.y_real.index) >= rs.WARMUP_DAYS) & base_real.notna().to_numpy()
    base_mae = float((data.y_real - base_real)[keep].abs().mean() / data.homes * 1000)
    n = int(round(0.3 * data.homes))
    herds = {"placebo": pd.Series(0.0, index=data.y_real.index),
             "own_herd": rs.price_layer(data, n),
             "foreign_herd": simulate_foreign(data.price, home_kw, ForeignConfig(n_devices=n))["total"]}
    if step == "settings":
        lib_new = imp.build_settings_library(data.price, data.pv_fc)
        print(f"settings library: {lib_new.shape[1]} curves")
    if step == "combined":
        lib_new = imp.build_settings_library(data.price, data.pv_fc)
        herds["foreign_jump"] = herds["foreign_herd"] * imp.ramp(herds["foreign_herd"].index, 365, 365)
    if step == "kalman":
        full = herds["foreign_herd"]
        herds["foreign_jump"] = full * imp.ramp(full.index, 365, 365)
        herds["foreign_ramp"] = full * imp.ramp(full.index, 300, 420)
        change = {"foreign_jump": 365, "foreign_ramp": 300}
    if step == "daytype":
        lib_new = imp.build_daytype_library(lib, data.temp)
        print(f"daytype library: {lib_new.shape[1]} curves")
        from fleetcast.foreign import HERD_RANGES
        r = dict(HERD_RANGES, plug_prob_weekend=0.5, winter_extra=0.4)
        herds["foreign_daytype_herd"] = simulate_foreign(data.price, home_kw, ForeignConfig(n_devices=n, ranges=r))["total"]

    rows, extra = {}, {}
    for name, herd in herds.items():
        if only and name != only:
            continue
        y = data.y_real + herd
        f = {"normal forecast only (no prices)": rs.normal_forecast(y, data)}
        jl, W = rs.joint_forecast(y, data, lib.to_numpy() / 1000, nonneg=True)
        f["baseline: joint VB, fleet library"] = jl
        if step == "gating":
            gf = gbm_features(data.price, data.pv_fc)
            f["baseline: hybrid B (always boosted)"] = rs.boost_residual(
                y, jl, np.column_stack([lib.to_numpy() / 1000, jl.fillna(0).to_numpy(), gf]))
            f["step gating: hybrid B, boosted only with a herd"], share_on = imp.gated_hybrid(y, data, lib.to_numpy(), data.homes)
            extra[name] = {"share of days boosted": share_on}
        elif step == "combined":
            gf = gbm_features(data.price, data.pv_fc)
            f["baseline: hybrid B (always boosted)"] = rs.boost_residual(
                y, jl, np.column_stack([lib.to_numpy() / 1000, jl.fillna(0).to_numpy(), gf]))
            f["step gating alone (fleet library)"], _ = imp.gated_hybrid(y, data, lib.to_numpy(), data.homes)
            js, _ = rs.joint_forecast(y, data, lib_new.to_numpy() / 1000, nonneg=True)
            f["step settings alone: joint VB, settings library"] = js
            f["combined: settings library + gated boosting"], share_on = imp.gated_hybrid(
                y, data, lib_new.to_numpy(), data.homes)
            extra[name] = {"combined: share of days boosted": round(share_on, 3)}
        elif step == "kalman":
            for tau in (7, 21):
                f[f"step kalman: joint VB, forgetting tau {tau} d"], _ = imp.joint_forecast_forgetting(
                    y, data, lib.to_numpy() / 1000, tau)
            try:
                gf = gbm_features(data.price, data.pv_fc)
                f["comparison: normal + GBM on raw price features"] = rs.boost_residual(y, f["normal forecast only (no prices)"], gf)
            except ImportError:
                pass
            if name in change:
                c = change[name]
                day = _day_codes(y.index)
                extra[name] = {}
                windows = {"days 0-6 after change": (0, 7), "days 7-20": (7, 21), "days 21-59": (21, 60),
                           "settled (days 120-240)": (120, 241)}
                for k, v in f.items():
                    e = (y - v).abs()
                    for lab, (a, b) in windows.items():
                        w = keep & (day >= c + a) & (day < c + b)
                        extra[name][f"{k} | {lab}"] = round(float(e[w].mean() / data.homes * 1000), 4)
        elif step in ("settings", "daytype"):
            js, Ws = rs.joint_forecast(y, data, lib_new.to_numpy() / 1000, nonneg=True)
            f[f"step {step}: joint VB, {step} library"] = js
            Ws.columns = lib_new.columns
            extra[name] = Ws.iloc[rs.WARMUP_DAYS:].mean().round(1).to_dict()
        else:
            raise SystemExit(f"unknown step {step}")
        f["oracle (herd known)"] = base_real + herd
        rows[name] = {k: float((y - v)[keep].abs().mean() / data.homes * 1000) for k, v in f.items()}
        print(name, {k: round(v, 4) for k, v in rows[name].items()})

    res = pd.DataFrame(rows).T
    normal = res["normal forecast only (no prices)"]
    for c in [c for c in res.columns if "|" not in c]:
        res[f"{c} | herd cost removed %"] = (100 * (normal - res[c]) / (normal - base_mae)).where(res.index != "placebo")
    pd.set_option("display.width", 220)
    print(f"\nStudy E, step {step}: MAE kW per home (no herd, no model: {base_mae:.4f})")
    print(res.round(4).T.to_string())
    for k, v in extra.items():
        print(f"{k}:")
        for kk, vv in (v.items() if isinstance(v, dict) else []):
            print(f"    {kk}: {vv}")
    if only:
        print("(--only: preview, nothing saved)")
        return
    out = ROOT / "outputs" / "study_e"
    out.mkdir(parents=True, exist_ok=True)
    res.to_csv(out / f"{step}_results.csv", float_format="%.4f")
    pd.DataFrame(extra).to_csv(out / f"{step}_details.csv")
    print(f"Saved to outputs/study_e/{step}_results.csv, {step}_details.csv")


if __name__ == "__main__":
    main()
