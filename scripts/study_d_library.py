"""Study D, part 2 - does an extended behaviour library close the gap, fairly tested?

The library (fleetcast/library.py) holds one representative device per documented control
family, with DEFAULT settings: the original three curves + evcc-style battery limits (40/70/100
EUR/MWh), an EMHASS-style optimiser, and three car charging plans. The herds use RANDOM settings
and mixes (fleetcast/foreign.py), so the model knows the families but not the parameters.

Tests (all on the real FeederBW feeders, joint models = supplier regression + curves):
  placebo        real feeders, no herd: does a 10-curve library start inventing a herd?
  own_herd       the Study C herd (30 % of homes, original three families)
  foreign_herd   the Study D herd (30 % of homes, evcc/EMHASS families, random settings)
  heldout_<fam>  foreign herd with one family removed from the library (the honest worst case:
                 software the supplier does not know about)
  design_default / design_grid   foreign herd, library of one device per family with default
                 settings (10 curves) / a settings grid (19 curves) instead of representative fleets
  ceiling_true_ranges   foreign herd, the fleet library built with the herd's TRUE setting ranges:
                 the method's ceiling (right families and settings, weights still fitted from meters)
  bound_expected_herd   no model: the no-herd normal forecast + the average of 6 independent herds
                 (other random seeds, true sizes, causal): how predictable the herd is at all the
                 day before, given perfect knowledge of families, settings and device counts

Run
    python scripts/study_d_library.py                 all tests, about 15 minutes on a laptop
    python scripts/study_d_library.py --only placebo  one test, preview, nothing saved
                                     (names: placebo, own_herd, foreign_herd, heldout, heldout_<family>,
                                      design_default, design_grid, ceiling_true_ranges, bound_expected_herd;
                                      the percentage needs foreign_herd in the same run)
    default library: per family a representative FLEET (average of 60 simulated devices with
    the library's own assumed setting ranges, library.LIBRARY_RANGES, which deliberately differ
    from the herd's, foreign.HERD_RANGES) + the original three curves = 8 curves
    --default   one device with default settings per family (10 curves)
    --grid      one device per point of a small settings grid (19 curves)
Outputs
    outputs/study_d/library_results.csv, library_weights.csv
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
from fleetcast import realstudy as rs  # noqa: E402
from fleetcast.foreign import HERD_RANGES, ForeignConfig, simulate_foreign  # noqa: E402
from fleetcast.library import FAMILIES, build_fleet_library, build_library, without  # noqa: E402
from fleetcast.models import _day_codes, gbm_features  # noqa: E402


def models(y, data, lib3, lib):
    """Normal forecast, joint VB with 3 curves, joint VB with the library, + boosted (if sklearn)."""
    out = {"normal forecast only (no prices)": rs.normal_forecast(y, data)}
    out["joint VB, original 3 curves"], _ = rs.joint_forecast(y, data, lib3.to_numpy() / 1000, nonneg=True)
    jl, W = rs.joint_forecast(y, data, lib.to_numpy() / 1000, nonneg=True)
    W.columns = lib.columns
    out["joint VB, library"] = jl
    try:
        gf = gbm_features(data.price, data.pv_fc)
        out["joint VB library + GBM (hybrid B)"] = rs.boost_residual(
            y, jl, np.column_stack([lib.to_numpy() / 1000, jl.fillna(0).to_numpy(), gf]))
        out["normal + GBM on raw price features"] = rs.boost_residual(y, out["normal forecast only (no prices)"], gf)
    except ImportError:
        print("scikit-learn not installed: boosted models skipped")
    return out, W


def score(y, fcs, homes, keep):
    return {k: float((y - f)[keep].abs().mean() / homes * 1000) for k, f in fcs.items()}


def main() -> None:
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    pd.set_option("display.width", 220)
    data = rs.load_real()
    if "--default" in sys.argv or "--grid" in sys.argv:
        lib = build_library(data.price, data.pv_fc, grid="--grid" in sys.argv)
        kind = "settings grid" if "--grid" in sys.argv else "one default device per family"
    else:
        lib = build_fleet_library(data.price, data.pv_fc)
        kind = "representative fleets with the library's own assumed settings"
    lib3 = lib[FAMILIES["original"]]
    print(f"library: {lib.shape[1]} curves ({kind})")
    home_kw = (data.y_real / data.homes * 1000).clip(lower=0)
    base_real = rs.normal_forecast(data.y_real, data)
    keep = (_day_codes(data.y_real.index) >= rs.WARMUP_DAYS) & base_real.notna().to_numpy()

    herds = {"placebo": pd.Series(0.0, index=data.y_real.index),
             "own_herd": rs.price_layer(data, int(round(0.3 * data.homes))),
             "foreign_herd": simulate_foreign(data.price, home_kw, ForeignConfig(n_devices=int(round(0.3 * data.homes))))["total"]}
    rows, weights = {}, {}
    base_mae = float((data.y_real - base_real)[keep].abs().mean() / data.homes * 1000)
    for name in ["placebo", "own_herd", "foreign_herd"]:
        if only and name != only:
            continue
        y = data.y_real + herds[name]
        fcs, W = models(y, data, lib3, lib)
        fcs["oracle (herd known)"] = base_real + herds[name]
        rows[name] = score(y, fcs, data.homes, keep)
        weights[name] = W.iloc[rs.WARMUP_DAYS:].mean()
        print(name, {k: round(v, 4) for k, v in rows[name].items()})
    y_f = data.y_real + herds["foreign_herd"]

    def want(name):
        return not only or only == name or (only == "heldout" and name.startswith("heldout_"))

    fams = (["evcc_battery", "optimizer", "ev_cheapest", "ev_continuous", "ev_limit"]
            if "batt_fleet" in lib.columns else ["batt_limit", "optimizer", "ev_cheapest", "ev_continuous", "ev_limit"])
    extra = {f"heldout_{fam}": (lambda fam=fam: without(lib, fam)) for fam in fams}
    extra["design_default"] = lambda: build_library(data.price, data.pv_fc, grid=False)
    extra["design_grid"] = lambda: build_library(data.price, data.pv_fc, grid=True)
    extra["ceiling_true_ranges"] = lambda: build_fleet_library(data.price, data.pv_fc, ranges=HERD_RANGES)
    for name, make in extra.items():
        if not want(name):
            continue
        jl, _ = rs.joint_forecast(y_f, data, make().to_numpy() / 1000, nonneg=True)
        rows[name] = score(y_f, {"joint VB, library": jl}, data.homes, keep)
        print(name, {k: round(v, 4) for k, v in rows[name].items()})
    if want("bound_expected_herd"):
        n = int(round(0.3 * data.homes))
        exp_herd = sum(simulate_foreign(data.price, home_kw, ForeignConfig(n_devices=n, seed=100 + k), causal=True)["total"]
                       for k in range(6)) / 6
        rows["bound_expected_herd"] = score(y_f, {"joint VB, library": base_real + exp_herd}, data.homes, keep)
        print("bound_expected_herd", {k: round(v, 4) for k, v in rows["bound_expected_herd"].items()})

    res = pd.DataFrame(rows).T
    # herd cost removed: (normal - model) / (normal - stage-1 normal). Rows without their own
    # normal forecast (held-out, designs, ceiling, bound) use the foreign herd's normal forecast.
    # The placebo has no herd cost (division by zero), so it gets no percentage.
    if "normal forecast only (no prices)" in res:
        ref = res["normal forecast only (no prices)"].copy()
        if "foreign_herd" in ref.index:
            ref = ref.fillna(ref["foreign_herd"])
        for c in [c for c in res.columns if "|" not in c]:
            pct = 100 * (ref - res[c]) / (ref - base_mae)
            res[f"{c} | herd cost removed %"] = pct.where(res.index != "placebo")
    print("\nMAE kW per home (stage-1 normal forecast without herd: %.4f)" % base_mae)
    print(res.round(4).T.to_string())
    if weights:
        print("\nLearned library weights (representative devices):")
        print(pd.DataFrame(weights).round(1).to_string())
    if only:
        print("(--only: preview, nothing saved)")
        return
    out = ROOT / "outputs" / "study_d"
    out.mkdir(parents=True, exist_ok=True)
    res.to_csv(out / "library_results.csv", float_format="%.4f")
    pd.DataFrame(weights).round(2).to_csv(out / "library_weights.csv")
    print("Saved to outputs/study_d/library_results.csv, library_weights.csv")


if __name__ == "__main__":
    main()
