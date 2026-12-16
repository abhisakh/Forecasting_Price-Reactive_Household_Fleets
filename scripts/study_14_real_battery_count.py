"""Step 22 - CAN THE MODEL COUNT THE REAL BATTERIES?

The question, in one line: the metadata says how many batteries this portfolio has. Can the
model, looking only at the meters, find that number?

Why this needed a new library family. Every battery in the FeederBW portfolio sits in a house
with PV: 25 of the 26 feeders have PV >= their battery power (median PV/battery ratio 2.31)
and NOT ONE feeder has a battery without PV. A PV-coupled battery fills from its own roof, so
it barely touches the grid - it cuts the midday export and covers the evening import. The
library had no curve for that behaviour, so the model could not have found them.

This study adds `pv_batt_fleet`: a PV-coupled self-consumption battery built from the
population's OWN installed PV per home and household consumption per home - public metadata a
supplier already has - and from no battery data at all. The DEVICE COUNT is never used to
build it, which is exactly what the study measures.

THE RESULT, IN ONE LINE: no, the count is not identified - and the reason is measurable. 88 %
of the PV-battery curve already lies inside the span of the normal forecast's features (which
contain the PV forecast and the quarter-hour calendar), so the curve's weight is not
determined by the data: it runs from 0 to tens of thousands depending only on how the ridge
is regularised, and the mean is dragged up by a few blown-up days. The price-driven curves are
in far better shape (R2 0.31-0.53 in the normal span) because the normal forecast uses no
prices at all.

Sections:
  A  the ground truth and the identifiability test
  B  the portfolio fit: what does the model claim, per family? (median, and the spread)
  C  the positive control: can the machinery find a herd it is handed?
  D  how far the count moves with the regularisation alone
  E  per feeder: claimed devices against each feeder's own batteries_kW

Run: .venv/bin/python scripts/study_14_real_battery_count.py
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

from fleetcast import realdata as rd  # noqa: E402
from fleetcast import realstudy as rs  # noqa: E402
from fleetcast.library import build_fleet_library, build_pv_battery_fleet  # noqa: E402

SEL = ROOT / "outputs" / "feederbw" / "study_c_feeders.csv"
MIN_KW_PER_DEVICE, MAX_KW_PER_DEVICE = 5.0, 10.0
PRICE_COLS = ("cheapest_n", "threshold", "staggered", "batt_fleet", "optimizer_fleet",
              "ev_cheapest_fleet", "ev_continuous_fleet", "ev_limit_fleet")


def simulate_pv_herd(price, pv_fc, pv_kwp, house_kwh, n_devices, seed=0):
    """A herd of PV-coupled batteries: one per sampled home, each with its own PV size, house
    load and battery size (not the library's fixed 10 kWh / 5 kW). Returns kW, portfolio total."""
    from fleetcast.strategies import MixConfig, _run, desires, home_profiles
    rng = np.random.default_rng(seed)
    n_pv, n_house = len(pv_kwp), len(house_kwh)
    kwp = np.array([pv_kwp[i % n_pv] for i in range(n_devices)], float)
    kwh = np.array([house_kwh[i % n_house] for i in range(n_devices)], float)
    cap = rng.uniform(MIN_KW_PER_DEVICE, MAX_KW_PER_DEVICE, n_devices)
    pmax = rng.uniform(3.0, 5.0, n_devices)
    pv_per_kwp, load_shape = home_profiles(price.index, pv_fc, None)
    pv_kw = pv_per_kwp[:, None] * kwp[None, :]
    house_kw = load_shape[:, None] * (kwh / 8766.0)[None, :]
    d_in, d_out = desires("self_consumption", price, cap, pmax, 0.95, rng, MixConfig(), pv_kw, house_kw)
    grid = _run(d_in, d_out, cap, pmax, 0.95, 0.5)
    return pd.Series(grid.sum(axis=1), index=price.index)


def joint_with_penalty(y, data, extra, lam_e, lag=2, window=56, lam=0.1):
    """rs.joint_forecast but with a ridge penalty on the curve columns as well.

    The repo's method leaves the curve columns UNPENALISED, which is fine for price-driven
    curves and fatal for a PV-driven one: the weight is then not determined by the data.
    """
    Xn = rs.normal_features(y.index, data.pv_fc, data.temp)
    X = np.column_stack([Xn, extra])
    k_n, k_e = Xn.shape[1], extra.shape[1]
    yy = y.to_numpy()
    day = rs._day_codes(y.index)
    W = np.full((day.max() + 1, k_e), np.nan)
    for d in range(day.max() + 1):
        train = (day <= d - lag) & (day > d - lag - window)
        if np.unique(day[train]).size < 28:
            continue
        active = np.ones(k_e, bool)
        beta = np.zeros(k_n + k_e)
        for _ in range(k_e + 1):
            cols = np.r_[np.arange(k_n), k_n + np.flatnonzero(active)]
            Xt = X[train][:, cols]
            reg = np.zeros(len(cols)); reg[:k_n] = lam; reg[k_n:] = lam_e
            beta = np.linalg.solve(Xt.T @ Xt + np.diag(reg) + 1e-9 * np.eye(len(cols)), Xt.T @ yy[train])
            we = beta[k_n:]
            if np.all(we >= 0) or not active.any():
                break
            idx_act = np.flatnonzero(active)
            active[idx_act[np.argmin(we)]] = False
        w_full = np.zeros(k_e); w_full[np.flatnonzero(active)] = beta[k_n:]
        W[d] = w_full
    return pd.DataFrame(W)


def main() -> None:
    pd.set_option("display.width", 210)
    data = rs.load_real()
    sel = pd.read_csv(SEL, index_col=0)
    H = "housing_units"

    pv_kwp = (sel["PV_systems_kW"] / sel[H]).to_numpy()
    house_kwh = (sel["mean_kW"] * 8760.0 / sel[H]).to_numpy()
    installed_kw = float(sel["batteries_kW"].sum())
    lo, hi = installed_kw / MAX_KW_PER_DEVICE, installed_kw / MIN_KW_PER_DEVICE

    print("=" * 100)
    print("A. THE GROUND TRUTH")
    print("=" * 100)
    print(f"  feeders {len(sel)}, homes {int(sel[H].sum())}, installed battery {installed_kw:.1f} kW "
          f"in {int((sel.batteries_kW > 0).sum())} feeders")
    print(f"  a household battery is {MIN_KW_PER_DEVICE:.0f}-{MAX_KW_PER_DEVICE:.0f} kW, so the fleet is "
          f"{lo:.0f}-{hi:.0f} devices")
    print(f"  feeders with a battery and NO PV: "
          f"{int(((sel.batteries_kW > 0) & (sel.PV_systems_kW == 0)).sum())}  <- every battery is PV-coupled")

    lib = build_fleet_library(data.price, data.pv_fc)
    lib["pv_batt_fleet"] = build_pv_battery_fleet(data.price, data.pv_fc, pv_kwp, house_kwh)
    lib_mw = lib.to_numpy() / 1000.0

    print("\n" + "=" * 100)
    print("A2. IDENTIFIABILITY: how much of each curve is already inside the normal forecast?")
    print("=" * 100)
    print("   (R2 of the curve regressed on the normal forecast's features; 1.0 = the curve")
    print("    carries nothing the normal forecast does not already have)")
    Xn = rs.normal_features(data.price.index, data.pv_fc, data.temp)
    ident = []
    for c in lib.columns:
        yv = lib[c].to_numpy()
        beta, *_ = np.linalg.lstsq(Xn, yv, rcond=None)
        resid = yv - Xn @ beta
        r2 = float(1 - resid.var() / yv.var())
        ident.append({"family": c, "r2_in_normal_span": r2,
                      "curve_kW_per_device": float(np.abs(yv).mean()),
                      "outside_span_kW_per_device": float(np.abs(resid).mean())})
    ident = pd.DataFrame(ident)
    print(ident.round(4).to_string(index=False))
    print()
    print("   the PV battery curve is the most degenerate: its weight is NOT determined by the data.")

    scenarios = {
        "real meters only (no simulated herd)": data.y_real,
        "control: + 55 simulated PV batteries": data.y_real + simulate_pv_herd(
            data.price, data.pv_fc, pv_kwp, house_kwh, 55, seed=3),
        "control: + 110 simulated PV batteries": data.y_real + simulate_pv_herd(
            data.price, data.pv_fc, pv_kwp, house_kwh, 110, seed=3),
        "control: + 80 price-steered batteries": data.y_real + rs.price_layer(data, 80),
    }

    print("\n" + "=" * 100)
    print("B. THE FIT: what does the model claim? (median over days, and the spread)")
    print("=" * 100)
    rows, spreads = [], []
    for label, y in scenarios.items():
        _, W = rs.joint_forecast(y, data, lib_mw, nonneg=True)
        W.columns = lib.columns
        v = W.iloc[rs.WARMUP_DAYS:]
        rows.append({"scenario": label, **{c: float(v[c].median()) for c in lib.columns}})
        spreads.append({"scenario": label, **{f"{c}_iqr": float(v[c].quantile(.75) - v[c].quantile(.25))
                                              for c in lib.columns}})
        print(f"  fitted: {label}")
    claims = pd.DataFrame(rows).set_index("scenario")
    iqr = pd.DataFrame(spreads).set_index("scenario")
    print()
    print("  median claimed devices per family:")
    print(claims.round(1).to_string())
    print()
    print("  inter-quartile range of the DAILY weight (how stable the count is):")
    print(iqr.round(1).to_string())

    print("\n" + "=" * 100)
    print("C. THE VERDICT ON THE REAL METERS")
    print("=" * 100)
    real = claims.loc["real meters only (no simulated herd)"]
    pv_claim = float(real["pv_batt_fleet"])
    price_claim = float(real[list(PRICE_COLS)].sum())
    print(f"  the model claims {pv_claim:.1f} PV-coupled devices (the truth is {lo:.0f}-{hi:.0f})")
    print(f"  and {price_claim:.1f} price-steered devices (the truth is none: these batteries")
    print( "  are self-consumption devices, not market-facing ones)")
    for label, n in (("control: + 55 simulated PV batteries", 55),
                     ("control: + 110 simulated PV batteries", 110)):
        c = float(claims.loc[label, "pv_batt_fleet"])
        print(f"  CONTROL: handed {n} simulated PV batteries, the model claims {c:.1f} "
              f"({c / n:.0%} of truth)")
    c = float(claims.loc["control: + 80 price-steered batteries", "pv_batt_fleet"])
    price_tot = float(claims.loc["control: + 80 price-steered batteries", list(PRICE_COLS)].sum())
    print(f"  CONTROL: handed 80 price-steered batteries, the model claims {price_tot:.1f} "
          f"price-steered and {c:.1f} PV-coupled")

    print("\n" + "=" * 100)
    print("D. HOW FAR THE COUNT MOVES WITH THE REGULARISATION ALONE")
    print("=" * 100)
    sweep = []
    pen_labels = {0.0: "none (the repo's method)", 1e-4: "1e-4", 1e-2: "1e-2", 1e-1: "1e-1"}
    for lam_e in (0.0, 1e-4, 1e-2, 1e-1):
        for label in ("real meters only (no simulated herd)", "control: + 55 simulated PV batteries"):
            W = joint_with_penalty(scenarios[label], data, lib_mw, lam_e)
            W.columns = lib.columns
            v = W["pv_batt_fleet"].dropna()
            p = W[list(PRICE_COLS)].sum(axis=1).dropna()
            sweep.append({"lam_e": lam_e, "penalty_label": pen_labels[lam_e], "scenario": label,
                          "pv_median": float(v.median()), "pv_max": float(v.max()),
                          "price_median": float(p.median())})
            print(f"  lam_e {lam_e:<8g} {label:38s} PV median {v.median():10.1f} "
                  f"(max {v.max():10.1f})  price median {p.median():8.1f}")
    sweep = pd.DataFrame(sweep)

    print("\n" + "=" * 100)
    print("E. PER FEEDER: claimed devices against each feeder's own batteries_kW")
    print("=" * 100)
    qh = rd.load_feeders_15min()
    filled, _ = rd.fill_feeder_gaps(qh, {})
    per = []
    for feeder in sel.index:
        f = int(feeder)
        if f not in filled.columns:
            continue
        y = filled[f].dropna() / 1000.0
        if len(y) < 2000:
            continue
        _, W = rs.joint_forecast(y, data, lib_mw, nonneg=True)
        W.columns = lib.columns
        v = W.iloc[rs.WARMUP_DAYS:]
        per.append({
            "feeder": f,
            "homes": int(sel.loc[feeder, H]),
            "batteries_kW": float(sel.loc[feeder, "batteries_kW"]),
            "PV_systems_kW": float(sel.loc[feeder, "PV_systems_kW"]),
            "claimed_pv_devices": float(v["pv_batt_fleet"].median()),
            "claimed_price_devices": float(v[list(PRICE_COLS)].sum(axis=1).median()),
        })
        print(f"  fitted feeder {f}")
    pf = pd.DataFrame(per)
    print()
    print(pf.round(2).to_string(index=False))
    withb, without = pf[pf.batteries_kW > 0], pf[pf.batteries_kW == 0]
    print()
    if len(without):
        print(f"  the {len(without)} feeder(s) WITHOUT a battery: claimed "
              f"{without.claimed_pv_devices.iloc[0]:.1f} devices (truth 0)")
    if len(withb):
        print(f"  feeders WITH a battery: claimed {withb.claimed_pv_devices.min():.1f}"
              f"-{withb.claimed_pv_devices.max():.1f} devices, median {withb.claimed_pv_devices.median():.1f}")
        print(f"  corr(claimed, batteries_kW) {np.corrcoef(withb.claimed_pv_devices, withb.batteries_kW)[0, 1]:+.3f}"
              f"   corr(claimed, PV_systems_kW) {np.corrcoef(withb.claimed_pv_devices, withb.PV_systems_kW)[0, 1]:+.3f}"
              f"   corr(claimed, homes) {np.corrcoef(withb.claimed_pv_devices, withb.homes)[0, 1]:+.3f}")
        print(f"  corr(batteries_kW, PV_systems_kW) {np.corrcoef(withb.batteries_kW, withb.PV_systems_kW)[0, 1]:+.3f}"
              "  <- the two labels are themselves correlated, so a per-feeder test cannot separate them")

    out = ROOT / "outputs" / "study_14_real_battery_count"
    out.mkdir(parents=True, exist_ok=True)
    claims.to_csv(out / "claims.csv", float_format="%.3f")
    iqr.to_csv(out / "claims_iqr.csv", float_format="%.3f")
    ident.to_csv(out / "identifiability.csv", index=False, float_format="%.6f")
    sweep.to_csv(out / "regularisation_sweep.csv", index=False, float_format="%.4f")
    pf.to_csv(out / "per_feeder.csv", index=False, float_format="%.3f")
    print(f"\nSaved to outputs/study_14_real_battery_count/ (5 files)")


if __name__ == "__main__":
    main()
