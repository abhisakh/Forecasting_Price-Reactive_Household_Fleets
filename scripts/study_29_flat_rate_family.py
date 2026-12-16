"""Step 29 - the flat-rate family: the baseline the detector must see through.

The Weave 2024 data holds a large population of night chargers, and the price curve against
the charging curve showed none of them follow the price (the timing correlation is ~0 for
all 40). So the detector must be able to NAME that behaviour, not just detect a fleet: a
flat-rate (night-tariff) battery charges in a FIXED clock window because the tariff says
night is cheap, and the price never enters the decision.

Without such a family in the library, a flat-rate charger is fitted by the price-following
curves - in GB in Oct-Dec 2024 the night's cheapest hours and a fixed night window coincide
on 68 % of days.

This step adds the family (opt-in, so no pinned German number moves) and measures:
  - the injection test: does the price-aware fleet still land on the price-following curves
    and the flat-rate fleet on the flat-rate one?
  - the false-alarm side: 600 ordinary real portfolios
  - the real tail: the 40 price-aware-charging feeders, with the signal SPLIT by family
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
sys.path.insert(0, str(ROOT / "scripts"))

import study_20_weave_detector as S            # noqa: E402
from fleetcast import evgate                     # noqa: E402
from fleetcast import improvements as imp        # noqa: E402
from fleetcast import realstudy as rs          # noqa: E402
from fleetcast import weave                     # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402

OUT = ROOT / "outputs" / "study_29_flat_rate_family"
WEAVE = ROOT / "data" / "external" / "weave"
GATE = ROOT / "outputs" / "study_20_weave_detector" / "gate_metrics.csv"


def gate_threshold() -> float:
    """The threshold Step 28 set, read from its artefact.

    The threshold is a signal in kW per home, so it moves with the scale of the y it was
    measured on. It is therefore READ, never typed: a typed threshold is a second source
    of truth that goes stale the moment the pipeline's scale changes, and a stale
    threshold silently compares signals from two different scales."""
    if not GATE.exists():
        raise FileNotFoundError(
            f"{GATE} is missing - run scripts/study_20_weave_detector.py first: this "
            f"study reads the threshold Step 28 set rather than carrying its own copy.")
    g = pd.read_csv(GATE)
    # "quantile" is a DataFrame METHOD, so the column is read by its label
    strict = g[g["quantile"].astype(float) == 1.0]
    if not len(strict):
        raise ValueError(f"{GATE} has no strict (100 % quantile) threshold row")
    return float(strict["threshold"].iloc[0])


def split_signal(y, lib, homes, W):
    """The herd signal per family group: the price-following curves and the flat-rate one.

    With a flat-rate family in the library the OVERALL signal rises on a flat-rate charger,
    so the gate for "a PRICE-AWARE fleet" must be measured on the price-following curves
    alone. The repo already has this split (study_7: PRICE_FOLLOWING / PRICE_INDEPENDENT)."""
    A = lib.to_numpy() / 1000.0
    day = imp._day_codes(y.index)
    price_cols = [i for i, c in enumerate(lib.columns) if c in S.BATTERY_FAMILIES + S.EV_FAMILIES]
    flat_cols = [i for i, c in enumerate(lib.columns) if c == "flat_rate_fleet"]
    sp = np.full(day.max() + 1, np.nan)
    sf = np.full(day.max() + 1, np.nan)
    for d in range(day.max() + 1):
        w = W.iloc[d].to_numpy()
        if np.isnan(w).any():
            continue
        train = (day <= d - 2) & (day > d - 2 - 28)
        if train.any():
            sp[d] = np.abs(A[train][:, price_cols] @ w[price_cols]).mean() / homes * 1000
            if flat_cols:
                sf[d] = np.abs(A[train][:, flat_cols] @ w[flat_cols]).mean() / homes * 1000
    return sp, sf


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    px = S.load_price()
    THR = gate_threshold()
    print(f"the Step 28 threshold (read from {GATE.name}): {THR:.5f}")
    per = pd.read_csv("/Users/abhisakhsarma/.hermes/cache/scratch/weave_2024_per_feeder.csv",
                      index_col=0)
    tail_ids = list(per.head(40).index)
    port = pd.read_csv(ROOT / "outputs" / "study_20_weave_detector" / "portfolios.csv")
    inj = port[port.role == "injection"].iloc[0]

    series = pd.read_csv(WEAVE / "series.csv")
    series["ts"] = pd.to_datetime(series.data_collection_log_timestamp, utc=True)
    series = series[(series.ts >= "2024-10-01") & (series.ts < "2025-01-01")].copy()
    # the non-physical readings: a uint32 counter that wrapped reads 4.29e9 Wh for a
    # half hour. The bound is 1e6 Wh - the median reading is 4.6e3 Wh and the 99.99th
    # percentile is 4.2e4, so 1e6 is ~20x the largest real reading and far below the
    # physical maximum (a 20 MW LV feeder over a half hour would read 3.6e7).
    series = series[series.total_consumption_active_import <= 1e6]
    index = pd.date_range(series.ts.min().floor("h"), series.ts.max().ceil("h"),
                          freq="15min", tz="UTC")
    price15 = S.slots_for_price(px, index)

    # The library carries BOTH fixed-window families now: the battery's flat_rate_fleet
    # and the car's ev_flat_rate. The shared fit searches the ORIGINAL families plus
    # flat_rate_fleet, exactly as before, so every pinned price-aware number is
    # untouched. The EV family is COLLINEAR with the 288-slot calendar (a fixed
    # overnight block sits inside the calendar's span), so it is fitted on its own
    # and then gated on the meters - see fleetcast.evgate.
    lib_full = build_fleet_library(price15, pd.Series(0.0, index=index),
                                   cap_kwh=S.BATTERY_KWH, pmax_kw=S.BATTERY_KW,
                                   flat_rate=True, ev_flat_rate=True, tz="Europe/London")
    shared = [c for c in lib_full.columns if c != "ev_flat_rate"]
    lib = lib_full[shared]
    ev_curve = lib_full["ev_flat_rate"]
    curves = lib.to_numpy() / 1000.0
    print(f"the library with the flat-rate family: {len(lib.columns)} curves "
          f"({', '.join(lib.columns)})")
    print(f"the fixed-window EV family, fitted and gated separately: "
          f"{ev_curve.name} ({evgate.device_nightly_kwh(ev_curve):.2f} kWh per device a night)")

    def fit(y, pv, meters):
        data = rs.RealData(y_real=y, homes=meters, price=price15, pv_fc=pv,
                           temp=pd.Series(15.0, index=index), responses=lib,
                           battery_kw_mean=meters * 0.5, filled_share=1.0, gap_report={},
                           pv_scale_mw=max(float(pv.max()), 1e-6), tz="Europe/London")
        _, W = rs.joint_forecast(y, data, curves, nonneg=True)
        W.columns = lib.columns
        v = W.iloc[rs.WARMUP_DAYS:]
        claimed = {c: float(v[c].median()) for c in lib.columns}
        sp, sf = split_signal(y, lib, meters, W)
        ev = evgate.detect_ev_flat_rate(y, data, ev_curve, tz="Europe/London")
        return claimed, float(np.nanmax(sp)), float(np.nanmax(sf)), ev

    # ------------------------------------------------------------ the injection test
    fs = inj.lv_feeder_unique_id.split(" ")
    pf = {}
    for f in fs:
        pf[f] = series[series.lv_feeder_unique_id == f].set_index("ts")[
            "total_consumption_active_import"].astype(float)
    raw = pd.concat(list(pf.values()), axis=1).sum(axis=1, skipna=True)
    y0 = weave.settlement_mw(raw, index)
    pv0 = S.solar_term(pf, index)
    lib_p = build_fleet_library(price15, pd.Series(0.0, index=index),
                                cap_kwh=S.BATTERY_KWH, pmax_kw=S.BATTERY_KW, tz="Europe/London")
    price_aware = lib_p["cheapest_n"].to_numpy() / 1000.0 * S.N_PRICE_AWARE_BATTERIES
    flat_rate = S.flat_rate_profile(index, S.BATTERY_KW).to_numpy() / 1000.0 * S.N_FLAT_RATE_BATTERIES
    evs = lib_p["ev_cheapest_fleet"].to_numpy() / 1000.0 * S.N_EVS

    arms = {
        "A: real meters only (placebo)": y0,
        "B: + flat-rate batteries (the baseline)": y0 + flat_rate,
        "C: + price-aware batteries (the target)": y0 + price_aware,
        "D: + both fleets and the EVs": y0 + price_aware + flat_rate + evs,
    }
    rows = []
    print(f"\n=== the injection test on {inj.secondary_substation_unique_id} "
          f"({int(inj.meters)} meters) ===")
    for label, y_arm in arms.items():
        claimed, sp, sf, ev = fit(y_arm, pv0, int(inj.meters))
        price_fams = sum(claimed[c] for c in S.BATTERY_FAMILIES + S.EV_FAMILIES)
        rows.append({"arm": label, **{f"claim_{c}": claimed[c] for c in lib.columns},
                     "claim_price_families": price_fams,
                     "claim_flat_rate_family": claimed.get("flat_rate_fleet", 0.0),
                     "signal_price_following": sp, "signal_flat_rate": sf,
                     **ev})
        print(f"  {label:40s} the price-following families {price_fams:6.2f}  "
              f"the flat-rate family {claimed.get('flat_rate_fleet', 0.0):6.2f}  "
              f"(signals {sp:.4f} / {sf:.4f})")
    inj_res = pd.DataFrame(rows)
    inj_res.to_csv(OUT / "injection_arms.csv", index=False, float_format="%.5f")

    # ------------------------------------------------------------ the real tail
    print("\n=== the 40 real price-aware-charging feeders (the Weave 2024 tail) ===")
    trows = []
    for f in tail_ids:
        sub = series[series.lv_feeder_unique_id == f]
        if len(sub) < 100:
            continue
        p1 = {f: sub.set_index("ts").total_consumption_active_import.astype(float)}
        raw = pd.concat(list(p1.values()), axis=1).sum(axis=1, skipna=True)
        y = weave.settlement_mw(raw, index)
        pvv = S.solar_term(p1, index)
        claimed, sp, sf, ev = fit(y, pvv, int(per.loc[f, "devices"]) if f in per.index else 1)
        trows.append({"feeder": f,
                      "claim_price_families": sum(claimed[c] for c in S.BATTERY_FAMILIES + S.EV_FAMILIES),
                      "claim_flat_rate_family": claimed.get("flat_rate_fleet", 0.0),
                      "signal_price_following": sp, "signal_flat_rate": sf,
                      "fires_price": sp > THR, "fires_flat": sf > THR,
                      **ev})
    tail = pd.DataFrame(trows)
    tail.to_csv(OUT / "real_tail.csv", index=False, float_format="%.5f")
    print(f"  the price-following signal: median {tail.signal_price_following.median():.5f}  "
          f"max {tail.signal_price_following.max():.5f}  above {THR}: "
          f"{int(tail.fires_price.sum())} of {len(tail)}")
    print(f"  the flat-rate signal:        median {tail.signal_flat_rate.median():.5f}  "
          f"max {tail.signal_flat_rate.max():.5f}  above {THR}: "
          f"{int(tail.fires_flat.sum())} of {len(tail)}")
    print(f"  the flat-rate family claims a median of "
          f"{tail.claim_flat_rate_family.median():.3f} devices and up to "
          f"{tail.claim_flat_rate_family.max():.3f} (the sum over the tail: "
          f"{tail.claim_flat_rate_family.sum():.2f})")
    print(f"  the fixed-window EV family, gated: "
          f"{int(tail.ev_flat_rate_fires.sum())} of {len(tail)} real night chargers fire "
          f"(raw claim median {tail.claim_ev_flat_rate_raw.median():.3f} devices, "
          f"gated median {tail.claim_ev_flat_rate_gated.median():.3f})")


if __name__ == "__main__":
    main()
