"""Step 29b - the false-alarm side: 600 ordinary real portfolios.

The north star's other half. The injection test shows the model FINDS an injected
fleet; this shows it does not invent one on ordinary portfolios. 600 residential
portfolios are drawn at random from the 2024 Weave population and fitted with the
library, and the count of portfolios whose daily signal exceeds the threshold the real
portfolios set is the false-alarm rate.

The threshold is READ from Step 28's artefact, never typed: it is a signal in kW per
home, so it moves with the scale of the y it was measured on, and a typed threshold
silently compares signals from two different scales.

Residentiality (no single feeder carrying more than 60 % of its load) is decided from
the daily aggregates, so no series is needed to select.

Run: .venv/bin/python scripts/study_29_false_alarms.py
Writes: outputs/study_29_false_alarms/false_alarms.csv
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
from fleetcast import evgate                   # noqa: E402
from fleetcast import improvements as imp      # noqa: E402
from fleetcast import realstudy as rs          # noqa: E402
from fleetcast import weave                     # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402

OUT = ROOT / "outputs" / "study_29_false_alarms"
WEAVE = ROOT / "data" / "external" / "weave"
GATE = ROOT / "outputs" / "study_20_weave_detector" / "gate_metrics.csv"
N_PORTFOLIOS = 600
SEED = 20261214


def gate_threshold() -> float:
    """The threshold Step 28 set, read from its artefact (see study_29_flat_rate_family)."""
    if not GATE.exists():
        raise FileNotFoundError(
            f"{GATE} is missing - run scripts/study_20_weave_detector.py first: this "
            f"study reads the threshold Step 28 set rather than carrying its own copy.")
    g = pd.read_csv(GATE)
    strict = g[g["quantile"].astype(float) == 1.0]
    if not len(strict):
        raise ValueError(f"{GATE} has no strict (100 % quantile) threshold row")
    return float(strict["threshold"].iloc[0])


def split_signal(y, lib, homes, W):
    """The herd signal per family group: the price-following curves and the flat-rate one.

    With a flat-rate family in the library the OVERALL signal rises on a flat-rate
    charger, so the gate for "a PRICE-AWARE fleet" must be measured on the
    price-following curves alone."""
    A = lib.to_numpy() / 1000.0
    day = imp._day_codes(y.index)
    price_cols = [i for i, c in enumerate(lib.columns)
                  if c in S.BATTERY_FAMILIES + S.EV_FAMILIES]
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


def select_portfolios() -> pd.DataFrame:
    """A random sample of residential portfolios, chosen from the daily aggregates."""
    daily = pd.read_parquet(WEAVE / "daily.parquet")
    feeders = pd.read_csv(WEAVE / "feeders.csv")
    g = daily.groupby("lv_feeder_unique_id")
    per_feeder = pd.DataFrame({
        "kwh_day": g.total.median() / 1000.0,
        "days": g.day.nunique(),
    }).join(feeders.set_index("lv_feeder_unique_id")[
        ["secondary_substation_unique_id", "devices"]])
    ss = per_feeder.groupby("secondary_substation_unique_id").agg(
        kwh_sum=("kwh_day", "sum"), kwh_max=("kwh_day", "max"),
        feeders=("kwh_day", "size"), meters=("devices", "max"), days=("days", "min"))
    ss["concentration"] = ss.kwh_max / ss.kwh_sum
    cand = ss[(ss.days >= 80) & (ss.meters >= 15) & (ss.feeders >= 2)
              & (ss.concentration < 0.6)]
    rng = np.random.default_rng(SEED)
    picked = cand.iloc[rng.choice(len(cand), size=min(N_PORTFOLIOS, len(cand)),
                                  replace=False)].copy()
    rows = []
    for sub, r in picked.iterrows():
        fs = feeders[feeders.secondary_substation_unique_id == sub].lv_feeder_unique_id.tolist()
        rows.append({"secondary_substation_unique_id": sub, "meters": int(r.meters),
                     "feeders": len(fs), "lv_feeder_unique_id": " ".join(fs)})
    return pd.DataFrame(rows)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    thr = gate_threshold()
    print(f"the Step 28 threshold (read from {GATE.name}): {thr:.5f}")
    port = select_portfolios()
    print(f"selected {len(port)} ordinary residential portfolios")

    lo, hi = pd.Timestamp("2024-10-01", tz="UTC"), pd.Timestamp("2025-01-01", tz="UTC")
    index = pd.date_range(lo, hi - pd.Timedelta(hours=1), freq="15min", tz="UTC")
    px = S.load_price()
    price15 = S.slots_for_price(px, index)
    # The library carries the fixed-window EV family too, but the SHARED fit does not
    # search it: the EV curve is collinear with the 288-slot calendar, and adding it to
    # the shared fit would move the price-aware false-alarm rate this study has pinned.
    # It is fitted on its own and gated on the meters - see fleetcast.evgate.
    lib_full = build_fleet_library(price15, pd.Series(0.0, index=index),
                                   cap_kwh=S.BATTERY_KWH, pmax_kw=S.BATTERY_KW,
                                   flat_rate=True, ev_flat_rate=True, tz="Europe/London")
    shared = [c for c in lib_full.columns if c != "ev_flat_rate"]
    lib = lib_full[shared]
    ev_curve = lib_full["ev_flat_rate"]
    curves = lib.to_numpy() / 1000.0

    want = {f for s in port.lv_feeder_unique_id for f in s.split(" ")}
    store: dict[str, list] = {}
    reader = pd.read_csv(WEAVE / "series.csv", usecols=[
        "lv_feeder_unique_id", "total_consumption_active_import",
        "data_collection_log_timestamp"], chunksize=400_000)
    for ch in reader:
        ch = ch[ch.lv_feeder_unique_id.isin(want)]
        if not len(ch):
            continue
        ts = pd.to_datetime(ch.data_collection_log_timestamp, utc=True)
        ch = ch[(ts >= lo) & (ts < hi)]
        if not len(ch):
            continue
        # The non-physical readings: a uint32 counter that wrapped reads 4.29e9 Wh
        # for a half hour, and a few readings sit just below that. The bound is
        # 1e6 Wh - the median reading is 4.6e3 Wh and the 99.99th percentile is
        # 4.2e4, so 1e6 is ~20x the largest real reading and still far below the
        # physical maximum (a 20 MW LV feeder over a half hour would read 3.6e7).
        # Anything above it is an instrument artefact, not a load. Without this
        # filter the portfolio claims hundreds of thousands of devices, and the
        # false-alarm RATE then looks plausible while being meaningless. (Step 28
        # does not need the filter: its residentiality rule skips the affected
        # substations, because the artefact lands on the one feeder that carries
        # the whole load.) The filter is applied BEFORE the timestamp column is
        # assigned, so the two have the same length.
        ch = ch[ch.total_consumption_active_import <= 1e6]
        if not len(ch):
            continue
        ts = pd.to_datetime(ch.data_collection_log_timestamp, utc=True)
        ch = ch.assign(ts=ts.to_numpy())
        for fid, sub in ch.groupby("lv_feeder_unique_id"):
            store.setdefault(fid, []).append(
                (sub.ts.to_numpy(), sub.total_consumption_active_import.to_numpy()))
    series = {}
    for fid, parts in store.items():
        idx = np.concatenate([p[0] for p in parts])
        val = np.concatenate([p[1] for p in parts])
        o = np.argsort(idx)
        series[fid] = pd.Series(val[o], index=pd.DatetimeIndex(idx[o], name="ts"))
    print(f"kept {sum(len(v.index) for v in series.values()):,} rows "
          f"for {len(series)} feeders")

    rows = []
    for _, p in port.iterrows():
        per = {f: series[f] for f in p.lv_feeder_unique_id.split(" ") if f in series}
        if not per:
            continue
        raw = pd.concat(list(per.values()), axis=1).sum(axis=1, skipna=True)
        y = weave.settlement_mw(raw, index)
        pv = S.solar_term(per, index)
        data = rs.RealData(y_real=y, homes=int(p.meters), price=price15, pv_fc=pv,
                           temp=pd.Series(15.0, index=index), responses=lib,
                           battery_kw_mean=int(p.meters) * 0.5, filled_share=1.0,
                           gap_report={}, pv_scale_mw=max(float(pv.max()), 1e-6),
                           tz="Europe/London")
        _, W = rs.joint_forecast(y, data, curves, nonneg=True)
        W.columns = lib.columns
        sig = imp.herd_signal(y, data, lib.to_numpy(), int(p.meters), W=W)
        sp, sf = split_signal(y, lib, int(p.meters), W)
        ev = evgate.detect_ev_flat_rate(y, data, ev_curve, tz="Europe/London")
        v = W.iloc[rs.WARMUP_DAYS:]
        row = {"portfolio": p.secondary_substation_unique_id, "meters": int(p.meters),
               "signal": float(np.nanmax(sig)),
               "signal_price_following": float(np.nanmax(sp)),
               "signal_flat_rate": float(np.nanmax(sf))}
        for c in lib.columns:
            row[f"claim_{c}"] = float(v[c].median())
        row.update(ev)
        rows.append(row)
    res = pd.DataFrame(rows)
    res["price_families"] = sum(res[f"claim_{c}"] for c in S.BATTERY_FAMILIES)
    res["claim_total"] = sum(res[f"claim_{c}"] for c in lib.columns)
    res.to_csv(OUT / "false_alarms.csv", index=False, float_format="%.5f")

    # a guard, not a cosmetic check: an unfiltered data artefact produces claims of
    # hundreds of thousands of devices, and the FALSE-ALARM RATE then looks plausible
    # while being meaningless. A portfolio claiming more devices than it has meters is
    # physically impossible, so the study stops rather than writing the artefact.
    impossible = res[res.claim_total > res.meters]
    if len(impossible):
        raise ValueError(
            f"{len(impossible)} portfolios claim more devices than they have meters "
            f"({impossible.claim_total.max():.1f} devices on "
            f"{int(impossible.meters.max())} meters). That is a data artefact, not a "
            f"result - check the series filter (the non-physical readings) before the fit.")

    fires = int((res.signal > thr).sum())
    fires_price = int((res.signal_price_following > thr).sum())
    fires_flat = int((res.signal_flat_rate > thr).sum())
    fires_ev = int(res.ev_flat_rate_fires.sum())
    print(f"\nthe false-alarm rate at the threshold {thr:.5f}:")
    print(f"  the overall signal:      {fires} of {len(res)} ({fires / len(res):.2%})")
    print(f"  the price-following one: {fires_price} of {len(res)} ({fires_price / len(res):.2%})")
    print(f"  the flat-rate one:       {fires_flat} of {len(res)} ({fires_flat / len(res):.2%})")
    print(f"  the gated fixed-window EV one: {fires_ev} of {len(res)} ({fires_ev / len(res):.2%})")
    print(f"    the raw claim: median {res.claim_ev_flat_rate_raw.median():.4f} devices, "
          f"max {res.claim_ev_flat_rate_raw.max():.4f}")
    print(f"    the energy condition alone passes on "
          f"{int(res.ev_flat_rate_energy_ok.sum())} of {len(res)}; the magnitude "
          f"condition on {int(res.ev_flat_rate_magnitude_ok.sum())}")
    print(f"  the signal: median {res.signal.median():.5f}  "
          f"99 % {res.signal.quantile(.99):.5f}  max {res.signal.max():.5f}")
    print(f"  the price-following families: median {res.price_families.median():.4f}  "
          f"max {res.price_families.max():.3f}")
    print(f"saved {OUT / 'false_alarms.csv'}")


if __name__ == "__main__":
    main()
