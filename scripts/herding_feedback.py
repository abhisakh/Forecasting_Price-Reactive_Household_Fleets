"""Step 2: when does the fleet's imbalance gain turn into a cost?

A national fleet of N steered batteries (same strategy as the supplier's) reacts to
the day-ahead price. A share u of its reaction is not anticipated by balance
responsible parties and shows up as system imbalance (NRV-Saldo), which moves reBAP.
The supplier owns a small part of that fleet and is settled at the new reBAP.

    python scripts/herding_feedback.py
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

from fleetcast.balancing import SpreadCurve, counterfactual_spread  # noqa: E402
from fleetcast.data import TZ, load_rebap, load_smard_day_ahead  # noqa: E402
from fleetcast.experiment import average_profile_forecast, persistence_forecast  # noqa: E402
from fleetcast.simulator import FleetConfig, simulate_cheapest_n  # noqa: E402

RAW = ROOT / "data" / "raw"
NATIONAL_DEVICES = [0, 10_000, 25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000, 2_000_000]
UNANTICIPATED = [1.0, 0.5]  # share of the national reaction nobody planned for
SUPPLIER_DEVICES = 20_000
SIM_DEVICES = 1000
WARMUP_DAYS = 30


def main() -> None:
    da = load_smard_day_ahead(RAW / "smard_day_ahead.csv").rename("da")
    rebap = load_rebap(RAW / "rebap.csv").rename("rebap")
    nrv = load_rebap(RAW / "nrv_saldo.csv", value_col="Deutschland").rename("nrv")
    m = pd.concat([da, rebap, nrv], axis=1, join="inner").dropna()
    spread = m["rebap"] - m["da"]
    curve = SpreadCurve(m["nrv"], spread)
    lo, hi = curve.observed_range
    print(f"Market data: {len(m)} quarter-hours. Observed NRV-Saldo range {lo:,.0f} to {hi:,.0f} MW")
    print(f"Curve slope beyond the observed range: low {curve.slope_lo:.3f}, high {curve.slope_hi:.3f} EUR/MWh per MW\n")

    sim = simulate_cheapest_n(m["da"], FleetConfig(n_devices=SIM_DEVICES))
    per_device_mw = sim["fleet_mw"] / SIM_DEVICES  # average grid power of one battery, MW
    avg_fc = average_profile_forecast(sim["fleet_mw"]) / SIM_DEVICES
    lag2_fc = persistence_forecast(sim["fleet_mw"], 2) / SIM_DEVICES

    local_day = m.index.tz_convert(TZ).normalize()
    keep = local_day >= local_day.min() + pd.Timedelta(days=WARMUP_DAYS)
    years = keep.sum() / 96 / 365.25

    rows = []
    for u in UNANTICIPATED:
        for n in NATIONAL_DEVICES:
            extra = per_device_mw * n * u  # MW, import positive -> system shorter
            new_spread = counterfactual_spread(spread, m["nrv"], extra, curve)
            err_blind = per_device_mw  # supplier ignores the fleet
            err_avg = per_device_mw - avg_fc
            cost_blind = (err_blind * 0.25 * new_spread)[keep].sum() / years
            cost_avg = (err_avg * 0.25 * new_spread)[keep].sum() / years
            cost_lag2 = ((per_device_mw - lag2_fc) * 0.25 * new_spread)[keep].sum() / years
            peak_gw = (extra.abs().max()) / 1000
            rows.append({
                "unanticipated_share": u, "national_devices": n, "peak_extra_imbalance_gw": round(peak_gw, 2),
                "eur_per_device_year_blind": cost_blind, "eur_per_device_year_average": cost_avg, "eur_per_device_year_lag2": cost_lag2,
                "supplier_eur_year_blind": cost_blind * SUPPLIER_DEVICES,
            })
    res = pd.DataFrame(rows)
    pd.set_option("display.width", 160)
    print(res.round(2).to_string(index=False))
    print("\nPositive = cost to the supplier; negative = gain. With a price-aware add-on (oracle), cost = 0,")
    print("so the blind or average column is also the maximum saving per device.")

    out_csv = ROOT / "outputs" / "herding_feedback.csv"
    res.to_csv(out_csv, index=False)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(7, 4))
        for u, g in res.groupby("unanticipated_share"):
            ax.plot(g["national_devices"] / 1e6, g["eur_per_device_year_blind"], marker="o", label=f"{int(u*100)}% unanticipated")
        ax.axhline(0, color="grey", lw=0.8)
        ax.set_xlabel("Steered batteries in Germany (millions)")
        ax.set_ylabel("EUR per battery per year (blind forecast)")
        ax.set_title("Imbalance result for a supplier as the national fleet grows")
        ax.legend()
        fig.tight_layout()
        fig.savefig(ROOT / "outputs" / "herding_feedback.png", dpi=150)
        print(f"Saved {out_csv.relative_to(ROOT)} and outputs/herding_feedback.png")
    except Exception as exc:  # plotting is optional
        print(f"Saved {out_csv.relative_to(ROOT)} (plot skipped: {exc})")


if __name__ == "__main__":
    main()
