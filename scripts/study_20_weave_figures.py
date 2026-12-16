"""Step 20 figures - the bar chart the project wants: what was really there, what the
model found, and the two classes counted separately.

Read: outputs/study_20_weave_detector/injection_arms.csv
Writes: outputs/study_20_weave_detector/weave_detector.png
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "study_20_weave_detector"

BATTERY_FAMILIES = ["cheapest_n", "threshold", "staggered", "batt_fleet", "optimizer_fleet"]
EV_FAMILIES = ["ev_cheapest_fleet", "ev_continuous_fleet", "ev_limit_fleet"]
INK, MUTED = "#1c1c1c", "#8a8a8a"


def main() -> None:
    arms = pd.read_csv(OUT / "injection_arms.csv")
    port = pd.read_csv(OUT / "portfolio_claims.csv")
    gate = pd.read_csv(OUT / "gate_metrics.csv")

    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.4),
                                   gridspec_kw={"width_ratios": [1.35, 1]})
    fig.patch.set_facecolor("white")

    # ---- left: what was really there, and what the model found
    rows = [
        ("price-aware\nbatteries", 20.0, "C: + price-aware batteries (the target)", "cheapest_n"),
        ("flat-rate\nbatteries", 20.0, "B: + flat-rate batteries (the baseline)", "batt_fleet"),
        ("EV\nchargers", 10.0, "D: + both battery fleets and EVs", "ev_cheapest_fleet"),
    ]
    labels = [r[0] for r in rows]
    truth = [r[1] for r in rows]
    claimed = []
    for _lbl, _t, arm, fam in rows:
        a = arms[arms.arm == arm].iloc[0]
        claimed.append(float(a[f"claim_{fam}"]))

    x = np.arange(len(labels))
    w = 0.36
    b1 = ax.bar(x - w / 2, truth, w, color=MUTED, label="actually there")
    b2 = ax.bar(x + w / 2, claimed, w, color=INK, label="the model found")
    for bars in (b1, b2):
        for b in bars:
            ax.annotate(f"{b.get_height():.1f}", (b.get_x() + b.get_width() / 2, b.get_height()),
                        ha="center", va="bottom", fontsize=10, color=INK)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("devices")
    ax.set_title("The model finds the price-aware batteries and misses the flat-rate ones",
                 loc="left", fontsize=12, color=INK)
    ax.legend(frameon=False, loc="upper right", fontsize=9)
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_ylim(0, 24)

    # ---- right: the false-alarm side, over the real portfolios
    ax2.hist(port.signal_max, bins=28, color=INK, alpha=0.85)
    thr = float(gate[gate["quantile"] == 1.0]["threshold"].iloc[0])
    treat = float(arms[arms.arm.str.startswith("D")].signal_max.iloc[0])
    ax2.axvline(thr, color="#b03a2e", lw=2, label=f"the threshold from the real portfolios\n({thr:.3f})")
    ax2.axvline(treat, color="#1f6f3f", lw=2, ls="--", label=f"the portfolio with a fleet\n({treat:.3f})")
    ax2.set_xlabel("the model's daily signal (kW per home)")
    ax2.set_ylabel("real portfolios")
    ax2.set_title(f"{len(port)} real residential portfolios, {int(gate.false_alarm_days.iloc[-1])} "
                  f"false-alarm days", loc="left", fontsize=12, color=INK)
    ax2.legend(frameon=False, fontsize=9)
    ax2.spines[["top", "right"]].set_visible(False)

    fig.tight_layout()
    fig.savefig(OUT / "weave_detector.png", dpi=160, bbox_inches="tight")
    print(f"wrote {OUT/'weave_detector.png'}")


if __name__ == "__main__":
    main()
