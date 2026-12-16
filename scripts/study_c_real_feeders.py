"""Study C - real German feeders (FeederBW) + a simulated price-steered battery layer.

Question
    On real household load (with real rooftop PV, real self-consumption batteries, real noise),
    how much accuracy does a supplier's normal forecast lose when a price-steered herd appears,
    and how much of that do the price-aware forecasters win back?

Data (docs/DATA_SOURCES.md)
    26 residential Netze BW low-voltage feeders, 1,238 homes, Apr 2023 - Mar 2025, 15 min;
    gaps filled from the same feeder's past only (same weekday 1-9 weeks earlier, else the median
    of its earlier values at that time of day). Real hourly DE-LU day-ahead prices of
    the same days (held for each quarter-hour), national day-ahead PV forecast (SMARD), feeder
    temperature (ICON-D2, used as a stand-in for a day-ahead temperature forecast).

Stages
    1  real feeders alone: today's baseline and the PLACEBO test - the virtual battery should
       learn (almost) no price-steered batteries here, because 2023-25 had no herd (Step 8).
    2  real feeders + simulated price layer. Only price strategies are simulated (cheapest-n,
       threshold, staggered; two-way, i.e. after MiSpeL); real self-consumption batteries are
       already in the measured data, so none are added. Two sizes:
         existing  - as many 5 kW / 10 kWh batteries as the feeders' installed battery kW
                     (mean of start and end of the period): "these batteries switch on price mode"
         existing_headroom - the same, but only the share of each battery that self-consumption
                     leaves free: 85 % in mid-winter, 25 % in mid-summer (assumption, see
                     fleetcast.realstudy.headroom); avoids using power the real batteries already use
         growth30  - 30 % of the 1,238 homes get a steered battery: "the herd grows"
    All simulated batteries lose 5 % per conversion (round trip 0.90), so the layer imports more
    energy than it exports.
    3  all forecasters on the stage-2 totals (same set as Studies A/B).

Normal forecast (all stages): learned from the meters, no prices (see fleetcast/realstudy.py).
Because it is learned from meters that already contain the herd, it absorbs the herd's average
daily shape. Two families of forecasters are therefore compared:
    residual: ...  the Study A/B forecasters on (meters - normal forecast)
    joint: ...     the supplier's normal regression EXTENDED by price information and fitted in
                   one go: + virtual-battery curves (weights >= 0), or + generic ridge price
                   features; hybrid B boosts the joint virtual battery's remaining error.
Oracle: the stage-1 normal forecast + the exact simulated herd.

How to read it
    herd_cost = MAE(stage 2) - MAE(stage 1) for the same forecaster: the accuracy the herd still
    costs that forecaster. For the normal forecast it is the cost of ignoring the herd.
    pct_of_herd_cost_removed = share of the normal forecast's herd cost that a forecaster wins
    back. No euros: reBAP is only on file from Oct 2025.

Run
    python scripts/study_c_real_feeders.py           full run, 15+ minutes on a laptop
                                                     (731 days x ~40 model fits per day)
    python scripts/study_c_real_feeders.py --quick   skips the held-out test (keeps heldout.csv)
    Gradient boosting and hybrids need scikit-learn.
Outputs
    outputs/study_c/results.csv, learned_mix.csv, heldout.csv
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

GROWTH_SHARE = 0.30


def main() -> None:
    quick = "--quick" in sys.argv  # skip the held-out test (about a third of the run time)
    pd.set_option("display.width", 220)
    data = rs.load_real()
    n_exist = int(round(data.battery_kw_mean / 5.0))
    n_growth = int(round(GROWTH_SHARE * data.homes))
    print(f"Study C: {data.homes} real homes, {data.y_real.index.min():%Y-%m-%d} .. {data.y_real.index.max():%Y-%m-%d}; "
          f"{100*data.filled_share:.1f} % of feeder quarter-hour cells gap-filled (past only): {data.gap_report}")
    print(f"scenario sizes: existing = {n_exist} steered batteries ({data.battery_kw_mean:.0f} kW installed), "
          f"growth30 = {n_growth}\n")

    base_real = rs.normal_forecast(data.y_real, data)
    zero = pd.Series(0.0, index=data.y_real.index)
    tables, mixes = {}, {}
    res1, w1, keep = rs.evaluate(data.y_real, base_real, data, zero, base_real)
    tables["stage1_real_only"], mixes["stage1_real_only"] = res1, w1
    herds = {}
    for name, n, hr in [("existing", n_exist, False), ("existing_headroom", n_exist, True),
                        ("growth30", n_growth, False)]:
        herd = rs.price_layer(data, n, with_headroom=hr)
        herds[name] = herd
        y = data.y_real + herd
        base = rs.normal_forecast(y, data)
        res, w, _ = rs.evaluate(y, base, data, herd, base_real)
        res["herd_cost_kw_per_home"] = res["mae_kw_per_home"] - res1["mae_kw_per_home"].reindex(res.index)
        normal_cost = res.loc["normal forecast only (no prices)", "herd_cost_kw_per_home"]
        res["pct_of_herd_cost_removed"] = 100 * (normal_cost - res["herd_cost_kw_per_home"]) / normal_cost
        tables[f"stage2_{name}"], mixes[f"stage2_{name}"] = res, w
        if name == "growth30" and not quick:
            ho = rs.heldout(y, data, keep)

    out = ROOT / "outputs" / "study_c"
    out.mkdir(parents=True, exist_ok=True)
    allres = pd.concat(tables, names=["stage", "forecast"])
    allres.to_csv(out / "results.csv", float_format="%.4f")
    mix = pd.DataFrame(mixes).round(1)
    hr_mean = float(rs.headroom(data.y_real.index).mean())
    sizes = [0, n_exist, n_exist * hr_mean, n_growth]
    mix.loc["true steered batteries (headroom: average active)"] = [round(x, 1) for x in sizes]
    for s in rs.PRICE_STRATEGIES:
        mix.loc[f"true {s}"] = [round(x * rs.PRICE_SHARES[s], 1) for x in sizes]
    mix.to_csv(out / "learned_mix.csv")
    if not quick:
        ho.to_csv(out / "heldout.csv", index=False)

    for k, t in tables.items():
        print(f"--- {k} (kW per home) ---")
        print(t.round(4).to_string(), "\n")
    print("Learned virtual-battery mix (representative 10 kWh / 5 kW batteries) vs truth:")
    print(mix.to_string())
    if not quick:
        print("\nHeld-out behaviour, growth30, MAE kW per home:")
        print(ho.round(4).to_string(index=False))
    for k, h in herds.items():
        e_in, e_out = h.clip(lower=0).sum() / 4, -h.clip(upper=0).sum() / 4
        print(f"herd {k}: mean |herd| {h.abs().mean()/data.homes*1000:.3f} kW per home; "
              f"imports {e_in:.0f} MWh, exports {e_out:.0f} MWh (ratio {e_out/e_in:.3f}, losses included)")
    print("Saved to outputs/study_c/ (results.csv, learned_mix.csv, heldout.csv)")


if __name__ == "__main__":
    main()
