"""Step 31 - the balancing group at 300-400 price-aware devices, at the real reBAP.

What the earlier steps did not have: the UNFORECASTED quarter-hour deviation of a
balancing group that contains a price-aware fleet, and what that deviation costs when
it is settled at the real reBAP.

The group is the repo's German portfolio - the 26 FeederBW feeders, 1,238 homes - whose
real load is shifted onto the 2025-26 calendar, so it meets the real 15-minute day-ahead
prices and the real reBAP. A herd of 300 or 400 price-aware devices is added to it
(the repo's price-steered layer: cheapest_n, threshold and staggered).

Three forecasts of the same group:

  baseline (no prices)      the supplier's normal forecast, refitted daily on its own
                            meters. It knows nothing about the price, so the herd's
                            price-following charging is UNFORECASTED: that is the
                            deviation this study measures and prices.
  fleet-aware (our model)   the same regression extended with the behaviour-curve
                            library, i.e. the herd scheduled into the Fahrplanmeldung.
                            What a supplier integrating our forecast actually gets.
  oracle (herd known)      the herd's true reaction added to the baseline: the
                            imbalance floor, the best any forecast could reach.

Outputs
    outputs/study_31_balancing_group/daily.csv      the deviation and its cost, per day
    outputs/study_31_balancing_group/profile.csv    the deviation by clock hour
    outputs/study_31_balancing_group/summary.csv    the arms compared, per herd size
    outputs/study_31_balancing_group/spread_curve.csv   the fitted merit-order curve

Run: .venv/bin/python scripts/study_31_balancing_group.py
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

from fleetcast import eurostudy as es  # noqa: E402
from fleetcast import realstudy as rs  # noqa: E402
from fleetcast.balancing import SpreadCurve  # noqa: E402
from fleetcast.data import cheap_window_mask, daily_cheapest_hours  # noqa: E402
from fleetcast.library import build_fleet_library  # noqa: E402
from fleetcast.models import _day_codes  # noqa: E402

OUT = ROOT / "outputs" / "study_31_balancing_group"
DEVICES = [300, 400]           # the brief's range, in price-aware devices
N_CHEAP_HOURS = 4              # the day's 4 cheapest hours, as in Step 30


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data, market = es.load_shifted()
    print(f"the group: {data.homes} homes, {data.y_real.index.min():%Y-%m-%d} .. "
          f"{data.y_real.index.max():%Y-%m-%d}, {len(data.y_real)} quarter-hours "
          f"with reBAP")

    # the merit-order curve: what a MW of extra system imbalance is worth in reBAP
    spread = market["rebap"] - market["da"]
    curve = SpreadCurve(market["nrv"], spread)
    lo, hi = curve.observed_range
    pd.DataFrame([{
        "slope_short_side_eur_mwh_per_mw": curve.slope_lo,
        "slope_long_side_eur_mwh_per_mw": curve.slope_hi,
        "observed_nrv_min_mw": lo,
        "observed_nrv_max_mw": hi,
        "days": int(market.index.tz_convert("Europe/Berlin").normalize().nunique()),
        "quarter_hours": int(len(market)),
        "mean_abs_spread_eur_mwh": float(spread.abs().mean()),
    }]).to_csv(OUT / "spread_curve.csv", index=False, float_format="%.6f")
    print(f"  the merit-order curve: slope {curve.slope_lo:.4f} / {curve.slope_hi:.4f} "
          f"EUR/MWh per MW, NRV-Saldo observed {lo:,.0f} .. {hi:,.0f} MW")

    # the market's cheap window: the days' 4 cheapest hours, which is where a
    # price-following herd charges
    cheap = daily_cheapest_hours(market["da"], n_hours=N_CHEAP_HOURS, tz="Europe/Berlin")
    in_cheap = cheap_window_mask(market.index, cheap, tz="Europe/Berlin")
    in_cheap = np.asarray(in_cheap)
    print(f"  the cheap window: {in_cheap.sum()} of {len(in_cheap)} quarter-hours")

    lib = build_fleet_library(data.price, data.pv_fc)
    curves = lib.to_numpy() / 1000.0

    # the baseline forecast of the REAL load, without the herd: the reference the
    # oracle adds the herd's true reaction to
    base_real = rs.normal_forecast(data.y_real, data)
    keep = (_day_codes(data.y_real.index) >= rs.WARMUP_DAYS) & base_real.notna().to_numpy()
    print(f"  the scored window: {int(keep.sum())} of {len(keep)} quarter-hours")

    daily_rows, profile_rows, summary_rows = [], [], []
    for n_dev in DEVICES:
        herd = rs.price_layer(data, n_dev)
        y = data.y_real + herd
        fc_base = rs.normal_forecast(y, data)
        fc_oracle = base_real + herd
        arms = {
            # the arm the supplier runs today: its own meters, no price knowledge
            "baseline (no prices)": (fc_base, fc_base),
            # our forecast: the herd scheduled into the Fahrplanmeldung
            "fleet-aware (our model)": (rs.joint_forecast(y, data, curves, nonneg=True)[0],
                                        fc_base),
            # the ceiling: the herd's true reaction added to the base-load forecast
            "oracle (herd known)": (fc_oracle, fc_base),
            # THE HERD'S OWN PART: what the schedule is missing because it does not
            # know the fleet, with the base load's own error taken out. This is the
            # deviation the fleet causes, not the deviation the portfolio has.
            "herd deviation (unforecast fleet)": (fc_oracle, fc_base),
        }
        prices = market["da"]
        rebap = market["rebap"]

        for name, (fc, ref) in arms.items():
            if name == "herd deviation (unforecast fleet)":
                # the fleet's contribution alone: the schedule gap the herd opens
                err = (fc - ref)[keep]
            else:
                err = (y - fc)[keep]
            err_mwh = err * 0.25
            signed = err_mwh * (rebap[keep] - prices[keep])
            exposure = err_mwh.abs() * (rebap[keep] - prices[keep]).abs()
            cheap_k = in_cheap[keep]

            # per day
            loc = y.index.tz_convert("Europe/Berlin")
            days = loc.normalize().to_numpy()[keep]
            df = pd.DataFrame({"day": days, "err_mwh": err_mwh.to_numpy(),
                               "signed_eur": signed.to_numpy(),
                               "exposure_eur": exposure.to_numpy(),
                               "cheap": cheap_k})
            for day, g in df.groupby("day"):
                daily_rows.append({
                    "devices": n_dev, "arm": name, "day": pd.Timestamp(day).date().isoformat(),
                    "err_mwh": float(g.err_mwh.sum()),
                    "abs_err_mwh": float(g.err_mwh.abs().sum()),
                    "signed_eur": float(g.signed_eur.sum()),
                    "exposure_eur": float(g.exposure_eur.sum()),
                    "cheap_err_mwh": float(g.loc[g.cheap, "err_mwh"].sum()),
                    "cheap_exposure_eur": float(g.loc[g.cheap, "exposure_eur"].sum()),
                    "cheap_share_of_abs_err": float(g.loc[g.cheap, "err_mwh"].abs().sum()
                                                    / g.err_mwh.abs().sum())
                    if g.err_mwh.abs().sum() > 0 else 0.0,
                })

            # the totals, for the summary
            per_year = 365.25 / (keep.sum() / 96)
            summary_rows.append({
                "devices": n_dev, "arm": name,
                "quarters_scored": int(keep.sum()),
                "mae_kw_per_home": float(err.abs().mean() / data.homes * 1000),
                "imbalance_mwh_per_year": float(err_mwh.abs().sum() * per_year),
                "signed_cost_eur_per_year": float(signed.sum() * per_year),
                "exposure_eur_per_year": float(exposure.sum() * per_year),
                "cheap_window_share_of_exposure": float(exposure[cheap_k].sum() / exposure.sum())
                if exposure.sum() > 0 else 0.0,
                "cheap_window_share_of_abs_err": float(err_mwh.abs()[cheap_k].sum()
                                                        / err_mwh.abs().sum())
                if err_mwh.abs().sum() > 0 else 0.0,
            })
            # the clock-hour profile of the deviation
            prof = pd.DataFrame({"hour": loc.hour.to_numpy()[keep],
                                 "err": err.to_numpy(), "exposure": exposure.to_numpy(),
                                 "cheap": cheap_k})
            for hour, g in prof.groupby("hour"):
                profile_rows.append({
                    "devices": n_dev, "arm": name, "hour": int(hour),
                    "mean_abs_deviation_mw": float(g.err.abs().mean()),
                    "mean_deviation_mw": float(g.err.mean()),
                    "mean_exposure_eur_per_quarter": float(g.exposure.mean()),
                    "cheap_window_share_of_exposure": float(g.loc[g.cheap, "exposure"].sum()
                                                            / g.exposure.sum())
                    if g.exposure.sum() > 0 else 0.0,
                })

    daily = pd.DataFrame(daily_rows)
    daily.to_csv(OUT / "daily.csv", index=False, float_format="%.6f")
    pd.DataFrame(profile_rows).to_csv(OUT / "profile.csv", index=False, float_format="%.6f")

    summary = pd.DataFrame(summary_rows)
    # the herd's own gross power: the size the brief asks for, so the panel can say
    # how big the fleet is and not only how wrong the schedule is
    for n_dev in DEVICES:
        herd = rs.price_layer(data, n_dev)
        summary.loc[(summary.devices == n_dev) & (summary.arm == "herd deviation (unforecast fleet)"),
                    "herd_peak_mw"] = float(herd.max())
        summary.loc[(summary.devices == n_dev) & (summary.arm == "herd deviation (unforecast fleet)"),
                    "herd_mean_abs_mw"] = float(herd.abs().mean())
    # what each arm removes relative to the price-blind baseline. The two arms get
    # their OWN columns: sharing one name would let the second overwrite the first.
    base = summary[summary.arm == "baseline (no prices)"].set_index("devices")
    for arm, suffix in (("fleet-aware (our model)", ""),
                        ("oracle (herd known)", "_oracle")):
        a = summary[summary.arm == arm].set_index("devices")
        for metric, col in (("imbalance_mwh_per_year", "avoided_imbalance_mwh_per_year"),
                            ("signed_cost_eur_per_year", "avoided_signed_cost_eur_per_year"),
                            ("exposure_eur_per_year", "avoided_exposure_eur_per_year")):
            saved = {dev: float(base.loc[dev, metric]) - float(a.loc[dev, metric])
                     for dev in summary["devices"].unique()}
            summary[f"{col}_vs_baseline{suffix}"] = (
                summary["devices"].map(saved).where(summary["arm"] == arm))
    summary.to_csv(OUT / "summary.csv", index=False, float_format="%.6f")

    pd.set_option("display.width", 200)
    print("\n=== the arms, per herd size ===")
    print(summary.round(3).to_string(index=False))
    print(f"\nsaved {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
