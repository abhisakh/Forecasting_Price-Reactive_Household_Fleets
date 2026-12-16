"""What drove the German system imbalance (NRV-Saldo) before MiSpeL?

Period: 1 Oct 2025 - 30 Sep 2026. Each source's share of the imbalance variance:
- load, wind onshore, wind offshore, solar: day-ahead forecast errors (SMARD), via a
  joint linear fit; share_i = cov(b_i * x_i, nrv) / var(nrv), which sums to the fit's R².
- batteries: not visible in the data; bottom-up estimate var(b) / var(nrv) for a one-way
  price-reactive fleet (simulator, discharge covers ~0.8 kW house use), half of it unplanned.
- other: everything not explained (intraday-corrected forecasts, plant outages, trading, noise).

    python scripts/imbalance_sources.py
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
from fleetcast.data import load_rebap, load_smard_day_ahead  # noqa: E402
from fleetcast.simulator import FleetConfig, simulate_cheapest_n  # noqa: E402

RAW = ROOT / "data" / "raw"
END = pd.Timestamp("2026-10-01", tz="Europe/Berlin").tz_convert("UTC")
FLEETS = {"low": 100_000, "high": 300_000}
UNPLANNED = 0.5


def main() -> None:
    f = pd.read_csv(RAW / "smard_forecast_vs_actual_15min.csv")
    f.index = pd.DatetimeIndex(pd.to_datetime(f.pop("utc_start"), utc=True))
    f = f * 4  # MWh per quarter-hour -> MW
    X = pd.DataFrame({  # positive = system shorter
        "Load": f.load_act - f.load_fc, "Wind onshore": f.won_fc - f.won_act,
        "Wind offshore": f.woff_fc - f.woff_act, "Solar": f.pv_fc - f.pv_act})
    nrv = load_rebap(RAW / "nrv_saldo.csv", value_col="Deutschland").rename("nrv")
    da = load_smard_day_ahead(RAW / "smard_day_ahead.csv").rename("da")
    d = pd.concat([X, nrv, da], axis=1, join="inner").dropna()
    d = d[d.index < END]
    y = d["nrv"].to_numpy(); var_y = y.var()
    A = np.column_stack([d[c] for c in X.columns] + [np.ones(len(d))])
    coef, *_ = np.linalg.lstsq(A, y, rcond=None)
    shares = {c: np.cov(coef[i] * d[c], y)[0, 1] / var_y for i, c in enumerate(X.columns)}

    sim = simulate_cheapest_n(d["da"], FleetConfig(n_devices=1000, max_export_kw=0.8))
    per_dev = sim["fleet_mw"] / 1000
    batt = {k: (per_dev * n * UNPLANNED).var() / var_y for k, n in FLEETS.items()}

    explained = sum(shares.values())
    rows = [{"source": k, "share_pct": 100 * v} for k, v in shares.items()]
    rows.append({"source": "Batteries (est. 100k-300k, one-way)", "share_pct": 100 * batt["low"], "share_high_pct": 100 * batt["high"]})
    rows.append({"source": "Other / not explained", "share_pct": 100 * (1 - explained - batt["low"])})
    res = pd.DataFrame(rows)
    print(f"{len(d)} quarter-hours, 1 Oct 2025 - 30 Sep 2026. NRV-Saldo std {np.sqrt(var_y):.0f} MW")
    print(res.round(2).to_string(index=False))
    res.to_csv(ROOT / "outputs" / "imbalance_sources.csv", index=False)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    order = res.sort_values("share_pct")
    ink, quiet, accent, grey = "#1f1f1f", "#6b6b6b", "#2b6cb0", "#b8b8b8"
    colors = [grey if s.startswith("Other") else accent for s in order["source"]]
    fig, ax = plt.subplots(figsize=(8, 3.6))
    bars = ax.barh(order["source"], order["share_pct"], color=colors, height=0.6)
    hi = res.loc[res.source.str.startswith("Batteries"), "share_high_pct"].iloc[0]
    yb = list(order["source"]).index(res.source[res.source.str.startswith("Batteries")].iloc[0])
    ax.plot([order["share_pct"].iloc[yb], hi], [yb, yb], color=ink, lw=1.5)
    for b, v, s in zip(bars, order["share_pct"], order["source"]):
        label = f"{abs(v):.1f}%" if not s.startswith("Batteries") else f"{v:.1f}–{hi:.1f}% (fleet size range)"
        x = (hi if s.startswith("Batteries") else v) + 1
        ax.text(x, b.get_y() + b.get_height() / 2, label, va="center", fontsize=9, color=ink)
    ax.set_xlim(0, 105)
    ax.set_xlabel("Share of the variance of the German grid imbalance (%)", color=quiet)
    fig.suptitle("Before MiSpeL, day-ahead forecast errors explain under 5% of the German\ngrid imbalance; home batteries could add up to about 3%",
                 x=0.01, ha="left", fontsize=11, color=ink)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(colors=quiet)
    fig.text(0.01, 0.01, "Data: SMARD, netztransparenz (NRV-Saldo), 1 Oct 2025–30 Sep 2026. Batteries: simulated bottom-up estimate, 50% unplanned.",
             fontsize=7.5, color=quiet)
    fig.tight_layout(rect=(0, 0.04, 1, 0.9))
    fig.savefig(ROOT / "outputs" / "imbalance_sources.png", dpi=160)
    print("Saved outputs/imbalance_sources.csv and .png")


if __name__ == "__main__":
    main()
