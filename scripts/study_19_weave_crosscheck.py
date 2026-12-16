"""The cross-check with the simulation: our price-steered curve against the real meters.

Our library's price-steered battery curve is built from the market's own price: it
charges in the day's cheapest hours. Rebuilt with the GB day-ahead price, it should look
like the real price-aware feeders' midday blocks - and unlike the ordinary feeders.

That is the cross-check: the simulation is checked against real meters, in the real
market, and the control is a real ordinary feeder from the same data.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().Parents[1] if False else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fleetcast.library import build_fleet_library  # noqa: E402

OUT = ROOT / "outputs" / "study_19_weave_dynamic_tariff"
BLUE, ORANGE, GREEN, GREY, RED = "#1f77b4", "#ff7f0e", "#2ca02c", "#888888", "#d62728"


def main() -> None:
    price = pd.read_csv(ROOT / "data/external/ember/United Kingdom.csv")
    price["ts"] = pd.to_datetime(price["Datetime (UTC)"], utc=True)
    px_h = price.set_index("ts")["Price (EUR/MWhe)"].astype(float).resample("h").mean()
    px_hb = px_h.resample("30min").mean().ffill()          # the half-hourly price
    px_hb = px_hb.loc["2026-01-01":]                        # the recent market only

    # our library, rebuilt for this market
    zero_pv = pd.Series(0.0, index=px_hb.index)
    lib = build_fleet_library(px_hb, zero_pv)
    sim = lib["cheapest_n"].astype(float)                   # kW per device

    per = pd.read_csv(OUT / "per_feeder.csv", index_col=0)
    per = per[per.days >= 60]
    series = pd.read_csv(ROOT / "data/external/weave/series.csv")
    series["ts"] = pd.to_datetime(series["data_collection_log_timestamp"], utc=True)

    cands = per.sort_values("disc_mean", ascending=False).head(5).index.tolist()
    controls = per[(per.disc_mean < 0)].sort_values(
        "disc_mean", ascending=False).head(4).index.tolist()

    def profile(feeders):
        acc = []
        for f in feeders:
            s = series[series.lv_feeder_unique_id == f]
            if s.empty:
                continue
            w = s.set_index("ts")["total_consumption_active_import"] / 1000.0
            h = w.index.tz_convert("Europe/London").hour.to_numpy()
            v = w.to_numpy()
            prof = np.zeros(24)
            for hh in range(24):
                m = h == hh
                prof[hh] = v[m].mean() if m.any() else np.nan
            acc.append(prof)
        return np.nanmean(np.vstack(acc), axis=0)

    cand_prof = profile(cands)
    ctrl_prof = profile(controls)
    sim_prof = np.array([sim[sim.index.tz_convert("Europe/London").hour == hh].mean()
                          for hh in range(24)])

    fig, axes = plt.subplots(1, 2, figsize=(15, 5.6))
    ax = axes[0]
    hours = np.arange(24)
    for prof, colour, label in ((cand_prof, ORANGE, "5 real price-aware feeders (the tail)"),
                                (ctrl_prof, GREY, "4 real ordinary feeders (the control)"),
                                (sim_prof, BLUE, "our simulated price-steered battery")):
        norm = prof / np.nanmax(prof) if np.nanmax(prof) else prof
        ax.plot(hours, norm, lw=2.2, color=colour, label=label)
    px_prof = np.array([px_h.groupby(px_h.index.tz_convert("Europe/London").hour).mean()[hh]
                        for hh in range(24)])
    ax2 = ax.twinx()
    ax2.plot(hours, px_prof, color=RED, lw=1.4, ls=":", label="GB price, average by hour")
    ax2.set_ylabel("EUR/MWh", color=RED)
    ax.tick_params(axis="y", labelcolor="black")
    ax.set_xlabel("hour of day (GB local)")
    ax.set_ylabel("import, each curve at its own peak")
    ax.set_xticks(hours[::2])
    ax.set_title("The simulation against the real meters: the same midday block", fontsize=12)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=9)
    ax.grid(alpha=0.25)

    # the same, in absolute terms, with the numbers on it
    ax = axes[1]
    ax.bar(hours - 0.22, cand_prof, width=0.4, color=ORANGE, alpha=0.85, label="the candidates (kW)")
    ax.bar(hours + 0.22, ctrl_prof, width=0.4, color=GREY, alpha=0.85, label="the controls (kW)")
    ax.plot(hours, sim_prof, color=BLUE, lw=2.2,
            label="our simulated price-steered battery (kW per device)")
    ax.set_xlabel("hour of day (GB local)")
    ax.set_ylabel("kW")
    ax.set_xticks(hours[::2])
    ax.legend(loc="upper left", fontsize=9)
    ax.set_title("In absolute terms: the candidates import in the middle of the day,\n"
                 "the ordinary feeders do not", fontsize=12)
    ax.grid(alpha=0.25)

    fig.suptitle("Step 19: our simulated price-steered charging, checked against real GB meters",
                 fontsize=13, y=1.0)
    fig.savefig(OUT / "weave_crosscheck.png", dpi=105, bbox_inches="tight")
    print("candidate profile (kW by hour):")
    print("  " + "  ".join(f"{h:02d}:{cand_prof[h]:.2f}" for h in range(0, 24, 2)))
    print("control profile (kW by hour):")
    print("  " + "  ".join(f"{h:02d}:{ctrl_prof[h]:.2f}" for h in range(0, 24, 2)))
    print("simulated price-steered curve (kW per device by hour):")
    print("  " + "  ".join(f"{h:02d}:{sim_prof[h]:.2f}" for h in range(0, 24, 2)))
    print(f"\nsaved {OUT/'weave_crosscheck.png'}")


if __name__ == "__main__":
    main()
