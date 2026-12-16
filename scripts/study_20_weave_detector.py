"""Step 20 - OUR DETECTOR ON REAL METERS: precision, recall, and the false-alarm rate.

The question the project needs answered: can the model find price-aware charging in real
household meters, and how accurately?

Real portfolios (one secondary substation each, from the 2024 whole-GB Weave smart-meter
data, SSEN and NGED), the real GB day-ahead price, and a solar term taken FROM THE DATA
(the meters' own midday depression - safe here because the GB market of Oct-Dec 2024 has
its cheapest hours at night, 66 % of them and 89 % in January, while the sun is at
midday, so the solar estimate cannot swallow the fleet).

Three arms:
  placebo    the real portfolio, nothing added. Whatever the model claims is a FALSE ALARM,
             and with 80 portfolios that gives a rate a supplier could quote.
  baseline   the real portfolio with FLAT-RATE batteries added: they charge in the same
             fixed night window every night, because that is what a flat/night tariff says.
             These are the batteries the model must NOT claim.
  treatment  the real portfolio with PRICE-AWARE batteries added: they charge in the day's
             cheapest hours, so their charging moves with the price. These are the target,
             and the injected truth is known exactly.

The devices are the MCS register's: 6.9 kWh / 3.68 kW for a household battery (the German
assumption of 10 kWh / 5 kW would overstate a fitted count by about a third). Vehicles are
counted separately, on the EV families, at their own sizes.

Run: .venv/bin/python scripts/study_20_weave_detector.py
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
from fleetcast import weave  # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402

WEAVE = ROOT / "data" / "external" / "weave"
OUT = ROOT / "outputs" / "study_20_weave_detector"
PRICE_FILE = ROOT / "data" / "external" / "ember" / "United Kingdom.csv"
BATTERY_KWH, BATTERY_KW = 6.9, 3.68        # the MCS register's median UK household battery
EV_KW = 9.35                               # the library's EV charger size
N_PRICE_AWARE_BATTERIES = 20
N_FLAT_RATE_BATTERIES = 20
N_EVS = 10
NIGHT_HOURS = list(range(23, 24)) + list(range(0, 7))
BATTERY_FAMILIES = ["cheapest_n", "threshold", "staggered", "batt_fleet", "optimizer_fleet"]
EV_FAMILIES = ["ev_cheapest_fleet", "ev_continuous_fleet", "ev_limit_fleet"]


def load_price() -> pd.Series:
    df = pd.read_csv(PRICE_FILE)
    ts = pd.to_datetime(df["Datetime (UTC)"], utc=True)
    px = pd.to_numeric(df["Price (EUR/MWhe)"], errors="coerce")
    s = pd.Series(px.to_numpy(), index=ts).sort_index()
    return s[~s.index.duplicated(keep="last")].dropna()


# the settlement-period placement and the energy -> power conversion live in the
# library (fleetcast.weave): the Weave readings are Wh per half hour, and the factor of
# two between an energy and a mean power is what every device count depends on.


def slots_for_price(px: pd.Series, index: pd.DatetimeIndex) -> pd.Series:
    """The hourly day-ahead price on the quarter-hour grid: the hour 01:00 covers the
    slots ending 01:15 to 02:00, so the price is simply carried forward."""
    return px.sort_index().reindex(index).ffill().bfill()


def solar_term(per_feeder: dict[str, pd.Series], index: pd.DatetimeIndex) -> pd.Series:
    """The portfolio's solar term (MW), from the meters' own midday depression.

    The dip is measured on the settlement periods, which are Wh per half hour, so it is
    converted with the period's duration like every other Weave energy. The term's
    absolute scale cancels in the fit (the PV feature is divided by the portfolio's own
    peak, `pv_scale_mw`), so this is unit correctness, not a change of result."""
    total = np.zeros(len(index))
    for f, s in per_feeder.items():
        s = s.reindex(index).ffill().bfill()
        hours = s.index.tz_convert("Europe/London").hour.to_numpy()
        v = s.to_numpy()
        evening = v[np.isin(hours, [18, 19, 20, 21, 22])]
        midday = v[np.isin(hours, [11, 12, 13, 14, 15, 16])]
        if len(evening) == 0 or len(midday) == 0:
            continue
        dip = max(0.0, float(np.median(evening)) - float(np.median(midday)))
        if dip <= 0:
            continue
        prof = np.zeros(len(index))
        m = np.isin(hours, [9, 10, 11, 12, 13, 14, 15, 16, 17, 18])
        if m.any():
            prof[m] = (np.median(evening) - v[m]) / dip
        total += np.clip(prof, 0, None) * dip
    # the dip is Wh per half hour; the term is a POWER (MW), so it is converted with
    # the settlement period's duration - see fleetcast.weave
    return pd.Series(total / weave.SETTLEMENT_HOURS / 1e6, index=index)


def flat_rate_profile(index: pd.DatetimeIndex, kw: float) -> pd.Series:
    """A battery on a flat/night tariff: the same charging window every night."""
    hours = index.tz_convert("Europe/London").hour.to_numpy()
    return pd.Series(np.where(np.isin(hours, NIGHT_HOURS), kw, 0.0), index=index)


def run_portfolio(y, price15, pv, homes, lib, curves):
    data = rs.RealData(
        y_real=y, homes=homes, price=price15, pv_fc=pv,
        temp=pd.Series(15.0, index=y.index), responses=lib,
        battery_kw_mean=homes * 0.5, filled_share=1.0, gap_report={},
        pv_scale_mw=max(float(pv.max()), 1e-6), tz="Europe/London")
    _, W = rs.joint_forecast(y, data, curves, nonneg=True)
    W.columns = lib.columns
    sig = imp.herd_signal(y, data, lib.to_numpy(), homes, W=W)
    return W, sig


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    px = load_price()
    port = pd.read_csv(OUT / "portfolios.csv")
    series = pd.read_csv(WEAVE / "series.csv")
    series["ts"] = pd.to_datetime(series["data_collection_log_timestamp"], utc=True)
    # the study window: the three months the 2024 whole-GB data covers
    series = series[(series.ts >= "2024-10-01") & (series.ts < "2025-01-01")].copy()
    print(f"portfolios: {len(port)}   series in the window: {len(series):,} rows, "
          f"{series.lv_feeder_unique_id.nunique()} feeders")

    index = pd.date_range(series.ts.min().floor("h"), series.ts.max().ceil("h"),
                          freq="15min", tz="UTC")
    price15 = slots_for_price(px, index)
    lib = build_fleet_library(price15, pd.Series(0.0, index=index),
                              cap_kwh=BATTERY_KWH, pmax_kw=BATTERY_KW)
    curves = lib.to_numpy() / 1000.0

    rows, sigs, daily_rows = [], {}, []
    for _, p in port.iterrows():
        fs = p.lv_feeder_unique_id.split(" ")
        per_feeder = {}
        for f in fs:
            s = series[series.lv_feeder_unique_id == f].set_index("ts")[
                "total_consumption_active_import"].astype(float)
            per_feeder[f] = s
        if not per_feeder:
            continue
        # the feeders have gaps; sum them with skipna, or one gap makes the whole
        # portfolio NaN and the fit returns nothing
        raw = pd.concat(list(per_feeder.values()), axis=1).sum(axis=1, skipna=True)
        y = weave.settlement_mw(raw, index)
        pv = solar_term(per_feeder, index)
        # a portfolio is residential if no single feeder carries more than 60 % of its
        # load; a commercial substation breaks the detector's assumptions (and it did:
        # one such portfolio produced 2,709 phantom devices)
        means = pd.concat(list(per_feeder.values()), axis=1).mean()
        concentration = float(means.max() / means.sum()) if means.sum() > 0 else 1.0
        if concentration > 0.6:
            print(f"  skipped {p.secondary_substation_unique_id}: not residential "
                  f"(one feeder carries {concentration:.0%} of the load)")
            continue
        W, sig = run_portfolio(y, price15, pv, int(p.meters), lib, curves)
        v = W.iloc[rs.WARMUP_DAYS:]
        med = {c: float(v[c].median()) for c in lib.columns}
        rows.append({"portfolio": p.secondary_substation_unique_id, "role": p.role,
                     "feeders": p.feeders, "meters": int(p.meters),
                     **{f"claim_{c}": med[c] for c in lib.columns},
                     "claim_total": float(sum(med.values())),
                     "signal_median": float(np.nanmedian(sig)),
                     "signal_max": float(np.nanmax(sig))})
        sigs[p.secondary_substation_unique_id] = sig
        # the signal is one value per day, so the days are the unique day codes
        daily_rows.append(pd.DataFrame({"portfolio": p.secondary_substation_unique_id,
                                        "day": np.unique(rs._day_codes(index)),
                                        "signal": np.asarray(sig)}))
        print(f"  {p.secondary_substation_unique_id} ({int(p.meters)} m): "
              f"claimed {sum(med.values()):.2f} devices, signal max {np.nanmax(sig):.4f}",
              flush=True)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "portfolio_claims.csv", index=False, float_format="%.5f")
    if daily_rows:
        # 10 decimals: the gate compares a signal against a threshold, and at 6 a signal
        # that ties the threshold reads back as equal, so a reader recomputing the day
        # counts from the artefact can land on a different answer than the study.
        pd.concat(daily_rows).to_csv(OUT / "portfolio_daily_signal.csv", index=False,
                                      float_format="%.10f")
    print(f"\nsaved {OUT/'portfolio_claims.csv'}")

    # ---------------------------------------------------------------- the injection test
    inj = port[port.role == "injection"].iloc[0]
    fs = inj.lv_feeder_unique_id.split(" ")
    per_feeder = {}
    for f in fs:
        s = series[series.lv_feeder_unique_id == f].set_index("ts")[
            "total_consumption_active_import"].astype(float)
        per_feeder[f] = s
    raw = pd.concat(list(per_feeder.values()), axis=1).sum(axis=1, skipna=True)
    y = weave.settlement_mw(raw, index)
    pv = solar_term(per_feeder, index)

    # the two fleets: price-aware batteries (the library's cheapest-N curve, so they
    # charge in the day's cheapest hours) and flat-rate batteries (a fixed night
    # window, because that is what a flat/night tariff says)
    price_aware = lib["cheapest_n"].to_numpy() / 1000.0 * N_PRICE_AWARE_BATTERIES
    flat_rate = flat_rate_profile(index, BATTERY_KW).to_numpy() / 1000.0 * N_FLAT_RATE_BATTERIES
    evs = lib["ev_cheapest_fleet"].to_numpy() / 1000.0 * N_EVS

    arms = {
        "A: real meters only (placebo)": y,
        "B: + flat-rate batteries (the baseline)": y + flat_rate,
        "C: + price-aware batteries (the target)": y + price_aware,
        "D: + both battery fleets and EVs": y + price_aware + flat_rate + evs,
    }
    # what was injected into each arm, so the artefact carries the truth it is
    # scored against: a reader (the dashboard included) must not have to know that
    # the study injected 20 and 10 devices.
    injected = {
        "A: real meters only (placebo)": (0, 0, 0),
        "B: + flat-rate batteries (the baseline)": (0, N_FLAT_RATE_BATTERIES, 0),
        "C: + price-aware batteries (the target)": (N_PRICE_AWARE_BATTERIES, 0, 0),
        "D: + both battery fleets and EVs": (N_PRICE_AWARE_BATTERIES, N_FLAT_RATE_BATTERIES, N_EVS),
    }
    print(f"\n=== the injection test on {inj.secondary_substation_unique_id} "
          f"({int(inj.meters)} meters) ===")
    print(f"  injected: {N_PRICE_AWARE_BATTERIES} price-aware batteries at {BATTERY_KW} kW, "
          f"{N_FLAT_RATE_BATTERIES} flat-rate batteries at {BATTERY_KW} kW, {N_EVS} EVs at {EV_KW} kW")
    res_rows, arm_sigs = [], {}
    for label, y_arm in arms.items():
        W, sig = run_portfolio(y_arm, price15, pv, int(inj.meters), lib, curves)
        arm_sigs[label] = sig
        v = W.iloc[rs.WARMUP_DAYS:]
        med = {c: float(v[c].median()) for c in lib.columns}
        n_price, n_flat, n_ev = injected[label]
        res_rows.append({"arm": label, **{f"claim_{c}": med[c] for c in lib.columns},
                          "injected_price_aware": n_price,
                          "injected_flat_rate": n_flat,
                          "injected_evs": n_ev,
                          "claim_total": float(sum(med.values())),
                          "signal_median": float(np.nanmedian(sig)),
                          "signal_max": float(np.nanmax(sig)),
                          "days_signal_above_0": float((sig > 0).mean())})
        print(f"  {label:44s} claimed {sum(med.values()):7.2f} devices "
              f"(battery families {sum(med[c] for c in BATTERY_FAMILIES):6.2f}, "
              f"EV families {sum(med[c] for c in EV_FAMILIES):6.2f}), "
              f"signal max {np.nanmax(sig):.4f}")
    inj_res = pd.DataFrame(res_rows)
    inj_res.to_csv(OUT / "injection_arms.csv", index=False, float_format="%.5f")

    for label, s in arm_sigs.items():
        pd.DataFrame({"day": np.unique(rs._day_codes(index)),
                      "signal": np.asarray(s)}).to_csv(
            OUT / ("arm_signal_" + label[0] + ".csv"), index=False, float_format="%.10f")

    # ----------------------------------------------------------------- the gate metrics
    # The threshold comes from the real portfolios alone (the placebo arms): the
    # supplier would only alarm on a portfolio whose daily signal beats every real
    # portfolio's. Then the treatment arm is scored against it.
    print("\n=== the gate: the threshold from the real portfolios alone ===")
    if daily_rows:
        dsg = pd.concat(daily_rows)
        thr_rows = []
        for q in (0.99, 1.0):
            thr = float(dsg.signal.quantile(q))
            treat_sig = np.asarray(arm_sigs["D: + both battery fleets and EVs"])
            treat_sig = treat_sig[np.isfinite(treat_sig)]
            fired = int((treat_sig > thr).sum())
            n_treat = int(len(treat_sig))
            # the false alarms: the real portfolios' days above the same threshold. The
            # denominator is the SCORED days only: the warm-up days have no signal yet
            # (the fit has no training window), so counting them as if they had been
            # scored and not fired would understate the false-alarm rate.
            fa = int((dsg.signal > thr).sum())
            n_real = int(dsg.signal.notna().sum())
            prec = 1 - fa / (fa + fired) if (fa + fired) else float("nan")
            rec = fired / n_treat if n_treat else float("nan")
            f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else float("nan")
            thr_rows.append({"quantile": q, "threshold": thr, "false_alarm_days": fa,
                             "real_days": n_real, "treatment_days_fired": fired,
                             "treatment_days": n_treat, "precision": prec, "recall": rec,
                             "f1": f1})
            print(f"  threshold {thr:.5f} (the {q:.0%} quantile of the real portfolios): "
                  f"the treatment arm fires on {fired}/{n_treat} days, "
                  f"the real portfolios fire on {fa}/{n_real} days "
                  f"-> precision {prec:.3f}, recall {rec:.3f}, F1 {f1:.3f}")
        # 10 decimals, for the same reason as the signals: the threshold is a SIGNAL and
        # the day counts are decided against it
        pd.DataFrame(thr_rows).to_csv(OUT / "gate_metrics.csv", index=False, float_format="%.10f")

        # the same gate as a sweep over thresholds, so the operating point can be read off
        # rather than tuned: every threshold, how many of the fleet's days it fires on, and
        # how many of the ordinary portfolios' days it fires on by mistake
        treat_sig = np.asarray(arm_sigs["D: + both battery fleets and EVs"])
        treat_sig = treat_sig[np.isfinite(treat_sig)]
        # the warm-up days have no signal yet, so they are NaN and must be dropped
        # BEFORE any max: a NaN in the array makes the whole sweep NaN.
        real_sig = dsg.signal.to_numpy()
        real_sig = real_sig[np.isfinite(real_sig)]
        real_max = float(real_sig.max())
        sweep_rows = []
        # the grid is rounded for readability, but the two thresholds the gate actually
        # uses are added UNROUNDED, so the sweep carries the same number as the gate
        # metrics and a reader can compare them exactly.
        grid = np.round(np.linspace(0.0, real_max, 41), 6)
        exact = np.array([float(dsg.signal.quantile(0.99)), real_max])
        for t in np.unique(np.concatenate([grid, exact])):
            if t < 0:
                continue
            f = int((treat_sig > t).sum())
            a = int((real_sig > t).sum())
            prec = 1 - a / (a + f) if (a + f) else float("nan")
            rec = f / len(treat_sig) if len(treat_sig) else float("nan")
            sweep_rows.append({"threshold": float(t), "treatment_days_fired": f,
                               "treatment_days": int(len(treat_sig)),
                               "false_alarm_days": a, "real_days": int(len(real_sig)),
                               "precision": prec, "recall": rec,
                               "f1": (2 * prec * rec / (prec + rec)) if (prec + rec) else float("nan")})
        pd.DataFrame(sweep_rows).to_csv(OUT / "threshold_sweep.csv", index=False,
                                         float_format="%.10f")

    print(f"\nsaved {OUT/'injection_arms.csv'} and {OUT/'gate_metrics.csv'}")


if __name__ == "__main__":
    main()
