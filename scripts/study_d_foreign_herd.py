"""Study D - can the model handle a herd it was NOT built for?

Question
    In Studies A-C the herd was simulated with the same behaviour family the virtual battery
    models (cheapest-n, threshold, staggered), a "home advantage". Here the herd follows the
    documented rules of real home-energy software that are NOT among the model's curves
    (fleetcast/foreign.py): evcc battery grid charging below an absolute price limit with
    discharge following the house load, an EMHASS-style daily optimiser, and evcc car charging
    plans (cheapest slots before departure, one block before departure, price limit + top-up).
    The forecasters are unchanged: the virtual battery still only has its three curves.

Setup
    Real FeederBW load as in Study C (stage 1 is read from outputs/study_c/results.csv if
    present). Two herds on top:
        foreign_batteries80  80 home batteries (the feeders' installed kW): 2/3 evcc, 1/3 optimiser
        foreign_mix30        371 devices (30 % of homes): 40 % evcc batteries, 20 % optimisers,
                             40 % cars with evcc charging plans (cars add new consumption)

How to read it
    Compare pct_of_herd_cost_removed with Study C. If the joint models still remove most of the
    herd cost although the herd's rules are foreign to them, the home advantage was not what made
    them work. The learned "batteries" are now only a description of the foreign herd in the
    model's own terms, not a count.

Run
    python scripts/study_d_foreign_herd.py      (about 10 minutes; GBM/hybrids need scikit-learn)
    python scripts/study_d_foreign_herd.py --only foreign_mix30   one scenario, preview, nothing saved
Outputs
    outputs/study_d/results.csv, learned_mix.csv, herd_components.csv
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fleetcast import realstudy as rs  # noqa: E402
from fleetcast.foreign import FOREIGN, ForeignConfig, simulate_foreign  # noqa: E402

SCENARIOS = {
    "foreign_batteries80": dict(n_devices=80, shares={"evcc_battery": 2 / 3, "optimizer": 1 / 3}),
    "foreign_mix30": dict(n_devices=371, shares=ForeignConfig().shares),
}


def stage1(data, base_real) -> pd.Series:
    """MAE per forecaster on the real feeders alone (reused from Study C when available)."""
    f = ROOT / "outputs/study_c/results.csv"
    if f.exists():
        r = pd.read_csv(f)
        r = r[r.stage == "stage1_real_only"].set_index("forecast")["mae_kw_per_home"]
        if len(r) >= 10:
            print("stage 1 taken from outputs/study_c/results.csv")
            return r
    zero = pd.Series(0.0, index=data.y_real.index)
    return rs.evaluate(data.y_real, base_real, data, zero, base_real)[0]["mae_kw_per_home"]


def main() -> None:
    pd.set_option("display.width", 220)
    data = rs.load_real()
    home_kw = (data.y_real / data.homes * 1000).clip(lower=0)  # average real home load, kW
    base_real = rs.normal_forecast(data.y_real, data)
    s1 = stage1(data, base_real)
    tables, mixes, comps = {}, {}, {}
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    for name, kw in SCENARIOS.items():
        if only and name != only:
            continue
        herd_parts = simulate_foreign(data.price, home_kw, ForeignConfig(**kw))
        herd = herd_parts["total"]
        comps[name] = (herd_parts[list(FOREIGN)].abs().mean() / data.homes * 1000).round(4)
        y = data.y_real + herd
        base = rs.normal_forecast(y, data)
        res, w, _ = rs.evaluate(y, base, data, herd, base_real)
        res["herd_cost_kw_per_home"] = res["mae_kw_per_home"] - s1.reindex(res.index)
        normal_cost = res.loc["normal forecast only (no prices)", "herd_cost_kw_per_home"]
        res["pct_of_herd_cost_removed"] = 100 * (normal_cost - res["herd_cost_kw_per_home"]) / normal_cost
        tables[name], mixes[name] = res, w
        print(f"--- {name} ({kw['n_devices']} devices; mean |herd| {herd.abs().mean()/data.homes*1000:.3f} kW per home) ---")
        print(res.round(4).to_string(), "\n")
    if only:
        print("(--only: preview, nothing saved)")
        return
    out = ROOT / "outputs" / "study_d"
    out.mkdir(parents=True, exist_ok=True)
    pd.concat(tables, names=["scenario", "forecast"]).to_csv(out / "results.csv", float_format="%.4f")
    pd.DataFrame(mixes).round(1).to_csv(out / "learned_mix.csv")
    pd.DataFrame(comps).to_csv(out / "herd_components.csv")
    print("Virtual-battery description of the foreign herd (representative batteries per curve):")
    print(pd.DataFrame(mixes).round(1).to_string())
    print("\nMean |grid effect| per behaviour, kW per home:")
    print(pd.DataFrame(comps).to_string())
    print("Saved to outputs/study_d/")


if __name__ == "__main__":
    main()
