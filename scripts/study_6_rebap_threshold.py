"""Step 14: at what herd size does the herd move the reBAP it settles against?

The study models a price-steered herd but settles the supplier's errors at
the HISTORICAL reBAP. That is right for the study's own scenarios (80 and
371 devices in one supplier's portfolio) and wrong in general: the herd's
own action changes the system imbalance, which changes reBAP, which the
supplier then settles against. And the historical reBAP cannot contain
that effect -- bidirectional home-battery trading was only legal from
1 October 2026, so 0.085 of the reBAP series' 1.08 years post-dates it.

This step measures where the feedback starts to matter, on a national herd:

  * the extra system imbalance the herd adds (MW), against the observed
    NRV-Saldo range;
  * the shift in the reBAP spread that follows, as a share of the mean
    |reBAP - day-ahead| spread;
  * the quarter-hours where the added imbalance pushes the grid across zero,
    which trigger the step in the reBAP curve (~30 EUR/MWh). Few hours,
    but they carry a large share of the total shift;
  * the point where the herd's own action flips the SIGN of the supplier's
    settlement -- the business-case break-even of Step 2.

The per-device series is SIGNED (herd / n_devices): a price-following herd
imports in some hours and exports in others, and only the signed part
shifts the imbalance. Using the mean absolute power would overstate the
effect by an order of magnitude.

    python scripts/study_6_rebap_threshold.py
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

from fleetcast.balancing import SpreadCurve, counterfactual_spread  # noqa: E402
from fleetcast.eurostudy import load_shifted  # noqa: E402
from fleetcast import realstudy as rs  # noqa: E402

# the national herd sizes of Step 2, so the two are comparable
NATIONAL_DEVICES = [1_000, 10_000, 25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000]
UNANTICIPATED = [1.0, 0.5]      # share of the national reaction nobody planned for
PORTFOLIO_DEVICES = [80, 371]   # the study's own scenarios, for comparison
# a shift of at least this share of the mean |spread| counts as "the price moved"
MATERIAL_SHIFT = 0.01
# the number of zero-crossing quarter-hours at which the effect is no longer a handful
MATERIAL_CROSSINGS = 100


def feedback(spread: pd.Series, nrv: pd.Series, extra: pd.Series, curve: SpreadCurve):
    """The spread shift and the quarter-hours that cross zero, for one extra imbalance."""
    shifted = counterfactual_spread(spread, nrv, extra, curve)
    delta = shifted - spread
    crossed = (nrv.to_numpy() * (nrv.to_numpy() + extra.to_numpy()) < 0)
    continuous = delta.copy()
    continuous[crossed] = np.nan      # the step at zero is counted separately
    return delta, crossed, continuous


def main() -> None:
    data, market = load_shifted()
    spread = market["rebap"] - market["da"]
    nrv = market["nrv"]
    curve = SpreadCurve(nrv, spread)
    mean_abs_spread = float(spread.abs().mean())
    lo, hi = curve.observed_range

    print(f"Market: {len(market)} quarter-hours, {market.index.min()} .. {market.index.max()}")
    print(f"  mean |reBAP - day-ahead| = {mean_abs_spread:.2f} EUR/MWh")
    print(f"  observed NRV-Saldo range {lo:,.0f} .. {hi:,.0f} MW; "
          f"curve slope beyond it {curve.slope_lo:.3f} / {curve.slope_hi:.3f} EUR/MWh per MW")

    # the herd's SIGNED power per device, from the study's own simulation
    herd = rs.price_layer(data, 80)
    per_device = herd / 80
    print(f"  herd power per device: mean {per_device.mean()*1000:+.4f} kW (signed), "
          f"mean |.| {per_device.abs().mean()*1000:.4f} kW")

    rows = []
    for u in UNANTICIPATED:
        for n in NATIONAL_DEVICES:
            extra = per_device * n * u
            delta, crossed, continuous = feedback(spread, nrv, extra, curve)
            cont_mean = float(np.nanmean(np.abs(continuous))) if np.isfinite(
                np.nanmean(np.abs(continuous))) else 0.0
            total = float(np.nansum(np.abs(delta)))
            if not np.isfinite(total):
                total = 0.0
            rows.append({
                "national_devices": n,
                "unanticipated_share": u,
                "extra_imbalance_mean_mw": float(extra.mean()),
                "extra_imbalance_mean_abs_mw": float(extra.abs().mean()),
                "extra_imbalance_max_abs_mw": float(extra.abs().max()),
                "mean_spread_shift_eur_mwh": float(np.nanmean(delta)),
                "continuous_shift_eur_mwh": cont_mean,
                "shift_as_share_of_mean_spread": cont_mean / mean_abs_spread,
                "quarter_hours_crossing_zero": int(crossed.sum()),
                "share_of_shift_in_those_hours": (float(np.nansum(np.abs(delta[crossed])) / total * 100)
                                                  if total > 0 else 0.0),
                "material": cont_mean / mean_abs_spread >= MATERIAL_SHIFT,
            })

    # the study's own portfolio scenarios, for scale
    for n in PORTFOLIO_DEVICES:
        h = rs.price_layer(data, n)
        extra = (h / n) * n            # the portfolio's own devices
        delta, crossed, continuous = feedback(spread, nrv, extra, curve)
        cont_mean = float(np.nanmean(np.abs(continuous))) if np.isfinite(
            np.nanmean(np.abs(continuous))) else 0.0
        total = float(np.nansum(np.abs(delta)))
        if not np.isfinite(total):
            total = 0.0
        rows.append({
            "national_devices": n,
            "unanticipated_share": 1.0,
            "extra_imbalance_mean_mw": float(extra.mean()),
            "extra_imbalance_mean_abs_mw": float(extra.abs().mean()),
            "extra_imbalance_max_abs_mw": float(extra.abs().max()),
            "mean_spread_shift_eur_mwh": float(np.nanmean(delta)),
            "continuous_shift_eur_mwh": cont_mean,
            "shift_as_share_of_mean_spread": cont_mean / mean_abs_spread,
            "quarter_hours_crossing_zero": int(crossed.sum()),
            "share_of_shift_in_those_hours": (float(np.nansum(np.abs(delta[crossed])) / total * 100)
                                              if total > 0 else 0.0),
            "material": cont_mean / mean_abs_spread >= MATERIAL_SHIFT,
        })

    res = pd.DataFrame(rows)
    res["scope"] = np.where(res.national_devices.isin(PORTFOLIO_DEVICES),
                            "one supplier's portfolio", "national herd")

    print("\nNational herd sweep (signed per-device series, as in Study F):")
    show = res[res.scope == "national herd"]
    for u in UNANTICIPATED:
        d = show[np.isclose(show.unanticipated_share, u)].sort_values("national_devices")
        print(f"\n  {u:.0%} unplanned:")
        print(d[["national_devices", "extra_imbalance_mean_abs_mw", "continuous_shift_eur_mwh",
                 "shift_as_share_of_mean_spread", "quarter_hours_crossing_zero",
                 "share_of_shift_in_those_hours"]].to_string(index=False,
                                                              float_format=lambda v: f"{v:,.4f}"))

    print("\n  The study's own scenarios, for scale:")
    print(res[res.scope == "one supplier's portfolio"][
        ["national_devices", "extra_imbalance_mean_abs_mw", "continuous_shift_eur_mwh",
         "shift_as_share_of_mean_spread", "quarter_hours_crossing_zero"]]
        .to_string(index=False, float_format=lambda v: f"{v:,.4f}"))

    # The thresholds, found by bisection rather than read off the sweep grid:
    # the grid is decades apart, and the answer is wanted precisely.
    def _at(n_dev: int, u: float):
        extra = per_device * n_dev * u
        delta, crossed, continuous = feedback(spread, nrv, extra, curve)
        cont_mean = float(np.nanmean(np.abs(continuous))) if np.isfinite(
            np.nanmean(np.abs(continuous))) else 0.0
        return cont_mean, int(crossed.sum())

    def _first(pred, hi: int = 4_000_000) -> int:
        lo = 1
        while lo < hi:
            mid = (lo + hi) // 2
            if pred(mid):
                hi = mid
            else:
                lo = mid + 1
        return lo

    thresholds = []
    for u in UNANTICIPATED:
        t_material = _first(lambda n: _at(n, u)[0] / mean_abs_spread >= MATERIAL_SHIFT)
        t_cross = _first(lambda n: _at(n, u)[1] >= MATERIAL_CROSSINGS)
        thresholds.append({"unanticipated_share": u,
                           "devices_for_material_shift": t_material,
                           "devices_for_100_zero_crossings": t_cross})
    th = pd.DataFrame(thresholds)
    print("\nThresholds (national herd, own80 behaviour):")
    print(th.to_string(index=False))

    out = ROOT / "outputs" / "study_6_rebap_threshold"
    out.mkdir(parents=True, exist_ok=True)
    res.to_csv(out / "sweep.csv", index=False, float_format="%.6f")
    th.to_csv(out / "thresholds.csv", index=False)
    print(f"\nSaved to outputs/study_6_rebap_threshold/sweep.csv, thresholds.csv")


if __name__ == "__main__":
    main()
