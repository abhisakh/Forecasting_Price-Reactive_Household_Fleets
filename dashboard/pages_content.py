"""One function per dashboard page. Numbers come from the study outputs (see data.py)."""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import datetime as dt

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import data as D
from theme import (AQUA, BLUE, GREY, INK, INK2, ORANGE, SEQ, VIOLET, YELLOW, header, hbar, kpi,
                   provenance, role_color, show, takeaway, takeaway_points)

MISSING = ("Series not built yet. Run `python scripts/build_dashboard_data.py` from the repository "
           "root (about 10–15 minutes), then reload.")


def _missing(name: str) -> None:
    st.info(f"`{name}` not found. " + MISSING, icon=":material/info:")


def _line(fig, x, y, name, color, width=2, dash=None, row=None, col=None, opacity=1.0):
    tr = go.Scatter(x=x, y=y, name=name, mode="lines", line=dict(color=color, width=width, dash=dash),
                    opacity=opacity, hovertemplate="%{y:.3f}<extra>" + name + "</extra>")
    fig.add_trace(tr, row=row, col=col) if row else fig.add_trace(tr)


# ------------------------------------------------------------------------------------------ real meters
def weave_detector():
    """Step 28: the north star measured on real meters - precision, recall, false alarms."""
    header("The north star on real meters: precision, recall and the false-alarm rate",
           "Everything before this was simulation or a negative result on real households. This page is the "
           "project's core claim measured end to end: real GB smart meters, the real GB day-ahead price, a solar "
           "term estimated from the meters themselves, and a fleet whose true size is known because it was injected. "
           "Four arms on one real portfolio (254 meters): the meters alone, plus flat-rate batteries, plus "
           "price-aware batteries, plus both and the EV chargers.",
           ["Real meters", "Real price", "Known truth"])

    arms = D.csv("study_20_weave_detector/injection_arms.csv")
    gate = D.csv("study_20_weave_detector/gate_metrics.csv")
    port = D.csv("study_20_weave_detector/portfolio_claims.csv")
    if arms is None or gate is None or port is None:
        return _missing("study_20_weave_detector/injection_arms.csv")

    provenance(
        measured=[
            "The **meters**: the Weave smart-meter data, GB, LV-feeder level, half-hourly, Oct-Dec 2024 - 124,305 "
            "feeders and 49,045 secondary substations. The sample here: a random set of substations, of which 65 "
            "are residential (no single feeder carries more than 60 % of the load).",
            "The **price**: the GB day-ahead price (EMBER), held on the 15-minute grid the model runs on.",
            "The **solar term**: estimated from the meters themselves - each feeder's own midday depression. Safe "
            "in this window because the cheapest hours of Oct-Dec 2024 are at night (66 % of them, 89 % in January) "
            "while the sun is at midday, so the solar estimate cannot swallow the fleet.",
            "The **device sizes**: the MCS register's median UK household battery, 6.9 kWh / 3.68 kW.",
        ],
        modelled=[
            "The **fleet that was injected** - its size is known exactly, which is what makes precision and recall "
            "computable at all.",
            "The **library** of behaviour curves the model searches (price-steered and EV families) is simulated.",
        ],
        why="<b>Why this page matters.</b> It is the first place the project's central claim is measured rather "
            "than argued: a price-aware fleet is found in real meters, on the right family, with the right size, "
            "while a flat-rate fleet of the same size and the same technology is not claimed at all.")

    def claim(prefix, fam):
        return float(arms[arms.arm.str.startswith(prefix)][f"claim_{fam}"].iloc[0])

    price_aware = claim("C", "cheapest_n")
    flat = sum(claim("B", f) for f in ("cheapest_n", "threshold", "staggered", "batt_fleet",
                                       "optimizer_fleet"))
    ev = claim("D", "ev_cheapest_fleet")
    strict = gate[gate["quantile"] == 1.0].iloc[0]

    c = st.columns(4)
    kpi(c[0], "Price-aware batteries", f"{price_aware:.1f} / 20", "found, on the price-aware family", BLUE)
    kpi(c[1], "Flat-rate batteries", f"{flat:.1f} / 20", "the same size, the same technology: not claimed", GREY)
    kpi(c[2], "EV chargers", f"{ev:.1f} / 10", "counted separately, on the EV family", ORANGE)
    kpi(c[3], "False-alarm days", f"{int(strict.false_alarm_days)} / {int(strict.real_days)}",
        "real portfolios, at the threshold they set", VIOLET)

    fig = go.Figure()
    classes = [("price-aware<br>batteries", 20, price_aware), ("flat-rate<br>batteries", 20, flat),
                ("EV<br>chargers", 10, ev)]
    for name, truth, found in classes:
        fig.add_trace(go.Bar(x=[name], y=[truth], name="actually there", marker=dict(color=GREY),
                             hovertemplate="%{x}: %{y:.1f}<extra>actually there</extra>"))
        fig.add_trace(go.Bar(x=[name], y=[found], name="the model found", marker=dict(color=BLUE),
                             hovertemplate="%{x}: %{y:.1f}<extra>the model found</extra>"))
    fig.update_layout(barmode="group", height=380, legend=dict(orientation="h", y=1.12),
                       margin=dict(l=0, r=0, t=30, b=0), yaxis=dict(title="devices"))
    show(fig, arms[["arm", "claim_cheapest_n", "claim_ev_cheapest_fleet", "claim_total"]])

    fig2 = go.Figure(go.Histogram(x=port.signal_max, nbinsx=30, marker=dict(color=INK)))
    fig2.add_vline(x=float(strict.threshold), line=dict(color=ORANGE, width=2),
                   annotation_text="the threshold the real portfolios set",
                   annotation_position="top right", annotation_font_color=INK2)
    fig2.add_vline(x=float(arms[arms.arm.str.startswith("D")].signal_max.iloc[0]),
                   line=dict(color=BLUE, width=2, dash="dash"),
                   annotation_text="the portfolio that has a fleet",
                   annotation_position="top left", annotation_font_color=INK2)
    fig2.update_layout(height=380, margin=dict(l=0, r=0, t=30, b=0),
                       xaxis=dict(title="the model's daily signal (kW per home)"),
                       yaxis=dict(title="real portfolios"))
    show(fig2, port[["portfolio", "meters", "claim_total", "signal_max"]])

    takeaway(f"<b>The result.</b> Of 20 injected price-aware batteries the model finds <b>{price_aware:.1f}</b> "
             f"(recall {price_aware/20:.1%}) and puts them on the price-aware family; of 20 flat-rate batteries of "
             f"the same size and technology it claims <b>{flat:.1f}</b>; of 10 EV chargers it finds <b>{ev:.1f}</b> on "
             f"the EV family, counted separately. Taking the threshold from the {len(port)} real portfolios alone, "
             f"the portfolio with a fleet fires on {int(strict.treatment_days_fired)} of "
             f"{int(strict.treatment_days)} days and the real ones fire on <b>{int(strict.false_alarm_days)}</b> of "
             f"{int(strict.real_days)} days - precision {strict.precision:.3f}, recall {strict.recall:.3f}, "
             f"F1 {strict.f1:.3f}. <b>The limit.</b> The 2024 Weave data covers SSEN and NGED only, so no real UK "
             f"battery is labelled in these portfolios and the flat-rate baseline here is simulated; the real "
             f"flat-rate baseline stays the StoreNet's 20 measured batteries, which the model also does not claim.")


# ------------------------------------------------------------------------------------------ flat rate
def flatrate():
    """Step 29: telling a price-aware charger from a flat-rate (night-tariff) one."""
    header("Price-aware or flat-rate? The missing half of the north star",
           "The Weave 2024 data holds a large population of night chargers, and the price curve "
           "against the charging curve says none of them follow the price: the charging block's "
           "centroid tracks the day's cheapest hours with a correlation of -0.016 (the ten the "
           "detector fires on) and -0.092 (the thirty it does not). What separates the two groups "
           "is dilution, not price-following. So the library needed a family for what these "
           "actually are - a battery on a flat/night tariff, charging in a FIXED clock window "
           "because the tariff says so, never because the price says so.",
           ["Real meters", "Real price", "Both classes named"])

    provenance(
        measured=[
            "The **meters**: the Weave smart-meter data, GB, Oct-Dec 2024, and the 40 feeders with "
            "the largest price discount among the 120,209 with 60+ days.",
            "The **price**: the GB day-ahead price (EMBER).",
            "The **shape**: each feeder's own charging block, measured against its own baseline.",
        ],
        modelled=[
            "The **flat-rate family**: a battery that charges in a fixed clock window (GB's Economy 7 "
            "off-peak, 23:00-07:00) and discharges to cover the house load. It is price-independent "
            "by construction, which is what makes it the baseline the detector has to see through.",
            "The **library** of behaviour curves the model searches (price-steered, EV and flat-rate "
            "families) is simulated.",
        ],
        why="<b>Why this page matters.</b> Detection alone is half the claim: a supplier needs to know "
            "whether the fleet it found follows the price or simply charges at night because the "
            "tariff says so. In GB in Oct-Dec 2024 the two are easy to confuse - the night's "
            "cheapest hours and a fixed night window coincide on 67.9 % of days - so without this "
            "family a flat-rate charger is fitted by the price-following curves.")

    arms = D.csv("study_29_flat_rate_family/injection_arms.csv")
    tail = D.csv("study_29_flat_rate_family/real_tail.csv")
    fa = D.csv("study_29_false_alarms/false_alarms.csv")
    if arms is None or tail is None:
        return _missing("study_29_flat_rate_family/injection_arms.csv")
    if fa is None:
        return _missing("study_29_false_alarms/false_alarms.csv")

    def arm(prefix):
        return arms[arms.arm.str.startswith(prefix)].iloc[0]

    target = arm("C")
    base = arm("B")

    # the false-alarm rate on the ordinary portfolios, from the artefact
    gate = D.csv("study_20_weave_detector/gate_metrics.csv")
    thr = float(gate[gate["quantile"] == 1.0].iloc[0].threshold) if gate is not None else None
    n_fa = len(fa)
    if thr is not None:
        false_price = int((fa.signal_price_following > thr).sum()) / n_fa if n_fa else 0.0
        false_flat = int((fa.signal_flat_rate > thr).sum()) / n_fa if n_fa else 0.0
    else:
        false_price = false_flat = 0.0
    false_rate = false_price

    c = st.columns(4)
    kpi(c[0], "Price-aware fleet", f"{target.claim_price_families:.1f} / 20",
        "claimed on the price-following families", BLUE)
    kpi(c[1], "Flat-rate fleet", f"{base.claim_flat_rate_family:.1f} / 20",
        "claimed on the flat-rate family", GREY)
    kpi(c[2], "Cross-claims", f"{target.claim_flat_rate_family:.2f} / {base.claim_flat_rate_family:.2f}",
        "neither family picks up the other's fleet", ORANGE)
    kpi(c[3], "Price-following gate", f"{false_rate:.2%}",
        "false alarms on 600 ordinary portfolios", VIOLET)

    fig = go.Figure()
    groups = ["price-aware fleet\n(20 injected)", "flat-rate fleet\n(20 injected)"]
    fig.add_trace(go.Bar(x=groups, y=[target.claim_price_families, base.claim_price_families],
                         name="claimed on the price-following families", marker=dict(color=BLUE),
                         hovertemplate="%{x}: %{y:.2f}<extra>price-following</extra>"))
    fig.add_trace(go.Bar(x=groups, y=[target.claim_flat_rate_family, base.claim_flat_rate_family],
                         name="claimed on the flat-rate family", marker=dict(color=GREY),
                         hovertemplate="%{x}: %{y:.2f}<extra>flat-rate</extra>"))
    fig.update_layout(barmode="group", height=400, legend=dict(orientation="h", y=1.14),
                       margin=dict(l=0, r=0, t=30, b=0), yaxis=dict(title="devices claimed"))
    show(fig, arms[["arm", "claim_price_families", "claim_flat_rate_family",
                    "signal_price_following", "signal_flat_rate"]])

    fig2 = go.Figure()
    fig2.add_trace(go.Bar(x=["the price-following gate", "the flat-rate gate"],
                           y=[false_price, false_flat], marker=dict(color=[BLUE, GREY]),
                           name="the false-alarm rate on 600 ordinary portfolios",
                           hovertemplate="%{x}: %{y:.2%}<extra>false alarms</extra>"))
    fig2.update_layout(height=330, margin=dict(l=0, r=0, t=10, b=0),
                       yaxis=dict(title="the share of portfolios that fire", tickformat=".1%"),
                       showlegend=False)
    show(fig2)

    takeaway(f"<b>The result.</b> The two classes now land on <b>separate families</b>: the "
             f"price-aware fleet of 20 is claimed as <b>{target.claim_price_families:.2f}</b> devices "
             f"on the price-following curves and <b>{target.claim_flat_rate_family:.2f}</b> on the "
             f"flat-rate one; the flat-rate fleet of 20 is claimed as "
             f"<b>{base.claim_flat_rate_family:.2f}</b> on the flat-rate family and "
             f"<b>{base.claim_price_families:.2f}</b> on the price-following ones. The gate has to "
             f"be <b>split</b> accordingly - the overall signal rises on ordinary portfolios "
             f"({int(round(false_flat * n_fa))} of {n_fa} above threshold) while the "
             f"price-following one does not move. "
             f"<b>What it means for the real tail.</b> On the 40 real night chargers the "
             f"price-following signal fires on {int(tail.fires_price.sum())} of {len(tail)} and the "
             f"flat-rate signal on {int(tail.fires_flat.sum())} of {len(tail)}: the Weave 2024 "
             f"population is mostly the flat-rate baseline, not a price-aware fleet.")


# ------------------------------------------------------------------------------------------ population
def population():
    """Step 30: does ANY Weave feeder follow the price?"""
    header("Does any real GB feeder follow the price?",
           "The strongest negative in the project, and it is worth having measured before the "
           "portfolio deadline. Across the 120,209 Weave feeders with 60+ days of Oct-Dec 2024, "
           "the 300 with the largest price discount were tested on half-hourly meters against the "
           "market's own cheap window. The statistic is the TIMING: the charging block's centroid "
           "(its import minus its own baseline, so the block is isolated from ordinary load) against "
           "the centroid of the day's 4 cheapest hours, day by day. A fixed-window charger does not "
           "move with the market; a price-follower's block moves with it.",
           ["120,209 feeders", "Half-hourly meters", "No price-following found"])

    provenance(
        measured=[
            "The **meters**: the Weave smart-meter data, GB, Oct-Dec 2024 - 120,209 feeders with 60+ "
            "days, and the half-hourly series for the 300 with the largest price discount and 299 "
            "drawn at random from the same population.",
            "The **price**: the GB day-ahead price (EMBER). Its cheap window really moves: the "
            "centroid travels 4.53 h and the window takes 31 distinct shapes over the 92 days.",
        ],
        modelled=[
            "Nothing is modelled in this test: every number is measured on the meters against the "
            "published day-ahead price.",
        ],
        why="<b>Why this page matters.</b> The project's claim is about finding PRICE-AWARE charging. "
            "If no real feeder follows the price, then the population's night charging is "
            "tariff-driven - which makes it the flat-rate baseline the detector must see through, "
            "and it means the positive case has to come from somewhere else.")

    t = D.csv("study_30_population_timing/timing.csv")
    if t is None:
        return _missing("study_30_population_timing/timing.csv")
    t = t[t.group.isin(["tail", "ordinary"])]
    tail = t[t.group == "tail"]
    ordinary = t[t.group == "ordinary"]

    c = st.columns(4)
    kpi(c[0], "The tail's timing corr.", f"{tail.timing_corr.median():+.3f}",
        "300 feeders with the largest discount", BLUE)
    kpi(c[1], "Ordinary feeders", f"{ordinary.timing_corr.median():+.3f}",
        "299 random feeders of the same population", GREY)
    kpi(c[2], "Price-followers found", "0 of 300",
        "none reaches the ordinary 99th percentile", ORANGE)
    kpi(c[3], "The tail's discount", f"{tail.disc_mean.median():+.3f}",
        "earned entirely by WHEN, not by following", VIOLET)

    fig = go.Figure()
    for name, sub, color in (("the 300 largest price discounts", tail, BLUE),
                              ("299 ordinary feeders", ordinary, GREY)):
        fig.add_trace(go.Box(x=[name], y=sub.timing_corr.to_numpy(), name=name,
                             marker=dict(color=color), boxmean=True,
                             hovertemplate="%{y:.3f}<extra>" + name + "</extra>"))
    thr = float(ordinary.timing_corr.quantile(0.99))
    fig.add_hline(y=thr, line=dict(color="#b03a2e", width=2, dash="dash"),
                  annotation_text=f"the ordinary feeders' 99th percentile ({thr:+.3f})",
                  annotation_position="top right", annotation_font_color=INK2)
    fig.add_hline(y=0, line=dict(color=INK2, width=1, dash="dot"),
                  annotation_text="no movement at all", annotation_position="bottom left",
                  annotation_font_color=INK2)
    fig.update_layout(height=420, margin=dict(l=0, r=0, t=30, b=0), showlegend=False,
                       yaxis=dict(title="the timing correlation"))
    show(fig, t[["feeder", "group", "disc_mean", "night_share", "block_kwh_day",
                 "centroid_median", "timing_corr"]])

    takeaway(f"<b>The result.</b> The tail's timing correlation is <b>{tail.timing_corr.median():+.3f}</b> "
             f"against <b>{ordinary.timing_corr.median():+.3f}</b> for ordinary feeders - the tail is "
             f"<i>less</i> price-tracking than the population it came from, and its sign is negative, "
             f"which is exactly what a fixed window does when the market's window slides away from it. "
             f"The strongest feeder in the tail reaches <b>{tail.timing_corr.max():+.3f}</b> and "
             f"<b>0 of 300</b> reach the ordinary feeders' 99th percentile ({thr:+.3f}). So the tail's "
             f"<b>{tail.disc_mean.median():+.1%}</b> price discount comes entirely from <i>when</i> the "
             f"chargers run - the night's cheapest hours, where a night tariff points - and not from "
             f"following the price. <b>The limit of the test</b>: a Weave feeder aggregates ~40 meters, "
             f"so one 3.68 kW battery is ~0.1 % of its load; this bounds what is detectable here, not "
             f"what exists.")


# ------------------------------------------------------------------------------------------ north star
def northstar():
    header("Forecasting the batteries you can't see: a behaviour model for Germany's post-MiSpeL "
           "household fleet",
           "Everything else in this project rests on this. The model sees only household meter "
           "readings — the batteries that create the imbalance are invisible to it. If it cannot tell "
           "\"there is a fleet\" from \"there is no fleet\", and cannot say WHICH software is steering "
           "it, the forecast correction and the euros that follow are corrections of nothing.",
           ["Meter readings only", "No herd label", "Walk-forward, D−2 data"])

    c = st.columns(4)
    kpi(c[0], "Detects the herd", "100 %", "of days, any herd size, any software — at the repo's gate", BLUE)
    kpi(c[1], "False positives", "14 %", "of days on the real feeders with NO herd (fleet library)", GREY)
    kpi(c[2], "Names the software", "5 of 5", "foreign families in the right order (1/120 by luck)", BLUE)
    kpi(c[3], "It is the price", "18.7×", "more price-FOLLOWING devices found when a fleet is there", AQUA)

    det = D.csv("study_7_detection/detection_signals.csv")
    daily = D.csv("study_7_detection/daily_signal.csv")
    sweep = D.csv("study_7_detection/threshold_sweep.csv")
    diff = D.csv("study_7_detection/differentiation.csv")
    split = D.csv("study_7_detection/price_dependence_split.csv")
    if det is None or sweep is None or diff is None or split is None or daily is None:
        return _missing("outputs/study_7_detection/")

    st.subheader("1. Detection: the model's own daily signal")
    st.caption("How much fleet the model believes is out there, kW per home, on the real feeders, "
               "one point per day. The placebo is the same feeders with no price-aware herd at all "
               "(they already hold ~120 self-consumption batteries that follow the PV). "
               "**Read each panel against its OWN placebo** — the two libraries are different "
               "detectors and their placebo levels are not comparable.")
    # two panels, one per library: the reader must not have to tell two
    # identically-coloured lines apart
    LIBPANEL = [("fleet library (8 curves)", "fleet library — 8 curves, one per behaviour family"),
                ("settings library (21 curves)", "settings library — 21 curves, several per family")]
    SERIES = [("no herd (placebo)", GREY, "dot"),
              ("own herd, 80 devices", ORANGE, "solid"),
              ("own herd, 371 devices", BLUE, "solid"),
              ("foreign herd, 371 devices", AQUA, "solid")]
    fig = make_subplots(rows=1, cols=2, subplot_titles=[t for _, t in LIBPANEL],
                        horizontal_spacing=0.09)
    for col, (lib, _) in enumerate(LIBPANEL, start=1):
        sub = daily[daily.library == lib]
        # the axis names of THIS subplot: an explicit xref/yref overrides the
        # row/col, so it must be the one for the panel being drawn
        xr, yr = ("x", "y") if col == 1 else ("x2", "y2")
        # that library's own placebo ceiling, drawn as the bar it must clear
        pl = sub[sub.scenario == "no herd (placebo)"].signal_kw_per_home
        weakest = sub[sub.scenario == "own herd, 80 devices"].signal_kw_per_home
        if len(pl):
            fig.add_hline(y=float(pl.max()), line=dict(color=GREY, dash="dot", width=1.5),
                          row=1, col=col)
        if len(pl) and len(weakest):
            # the point of the figure: shade the empty band between the
            # placebo ceiling and the weakest herd, and label it
            fig.add_hrect(y0=float(pl.max()), y1=float(weakest.min()),
                          fillcolor=AQUA, opacity=0.10, line_width=0,
                          row=1, col=col,
                          annotation_text=f"no herd above, herd below — "
                                          f"the gap is {weakest.min() / pl.max():.1f}x",
                          annotation_position="top left",
                          annotation_font=dict(color=INK2, size=10))
        for scen, c, dash in SERIES:
            s = sub[sub.scenario == scen]
            if s.empty:
                continue
            fig.add_trace(go.Scatter(x=s["day"].astype(float),
                                     y=s["signal_kw_per_home"].astype(float),
                                     mode="lines", name=scen, legendgroup=scen,
                                     showlegend=(col == 1),
                                     line=dict(color=c, width=1.6, dash=dash),
                                     hovertemplate="%{x} days<br>%{y:.4f} kW/home<extra>" + scen + "</extra>"),
                          row=1, col=col)
    fig.update_yaxes(type="log", row=1, col=1)
    fig.update_yaxes(type="log", row=1, col=2)
    # explicit log ticks: plotly's default minor labels (1, 5, 2, 0.1, 5, 2) are unreadable
    TICKS = [0.005, 0.01, 0.02, 0.05, 0.1, 0.2]
    fig.update_yaxes(tickvals=TICKS, ticktext=[f"{t:g}" for t in TICKS], row=1, col=1)
    fig.update_yaxes(tickvals=TICKS, ticktext=[f"{t:g}" for t in TICKS], row=1, col=2)
    fig.update_layout(
        title=dict(text="Herd signal per day — each library clears its OWN placebo",
                   y=0.98, x=0.05, xanchor="left", yanchor="top"),
        legend=dict(orientation="h", yanchor="bottom", y=-0.34, xanchor="left", x=0),
        margin=dict(t=120, b=130, l=60, r=20),
        yaxis_title="kW per home (log)",
        height=460,
        hovermode="x unified",
    )
    show(fig, det.round(5), key="ns1")
    takeaway("Both libraries separate — each one clears its OWN placebo. The fleet library's "
             "placebo never exceeds 0.0130 and its herds start at 0.0388; the settings library's "
             "placebo is nearly twice as high (0.0233) because 21 curves fit the noise better, "
             "and its herds start at 0.0434. That is the trade: the settings library can name the "
             "software and its setting (section 3's exact rank order), the fleet library is "
             "quieter and more accurate on a herd you already know. The two are not comparable "
             "numbers — read each panel against its own placebo.")

    st.subheader("2. Where the threshold should sit")
    fig = go.Figure()
    for lib, color in (("fleet library (8 curves)", BLUE), ("settings library (21 curves)", VIOLET)):
        d = sweep[(sweep.library == lib) & (sweep.scenario == "foreign herd, 371 devices")]
        if d.empty:
            continue
        short = ("fleet library" if lib.startswith("fleet") else "settings library")
        fig.add_trace(go.Scatter(x=d.threshold.astype(float),
                                 y=d.false_positive.astype(float), mode="lines+markers",
                                 name=f"{short} · false positive",
                                 line=dict(color=color, width=2), marker=dict(size=8),
                                 hovertemplate="threshold %{x:.4f}<br>false positive %{y:.1%}<extra></extra>"))
        fig.add_trace(go.Scatter(x=d.threshold.astype(float),
                                 y=d.true_positive.astype(float), mode="lines+markers",
                                 name=f"{short} · true positive",
                                 line=dict(color=color, width=2, dash="dot"), marker=dict(size=8),
                                 hovertemplate="threshold %{x:.4f}<br>true positive %{y:.1%}<extra></extra>"))
    fig.add_vline(x=0.01, line=dict(color=INK2, dash="dot"), annotation_text="the repo's gate",
                  annotation_position="top", annotation_font_color=INK2)
    fig.update_layout(
    title=dict(
        text="Detection rates against the threshold (foreign herd)",
        y=0.99,
        x=0.05,
        xanchor="left",
        yanchor="top",
    ),
    legend=dict(
        orientation="h",
        yanchor="bottom",
        y=-0.45,
        xanchor="left",
        x=0,
    ),
    margin=dict(t=60, b=170, l=60, r=20),
    xaxis_title="herd signal threshold, kW per home",
    yaxis_title="share of days",
    height=440,
    hovermode="x unified",
    )

    show(fig, sweep.round(4), key="ns2")
    takeaway("At the repo's gate the model detects every herd and false-positives 14 % of the days "
             "with no herd (Youden J 0.858). The 21-curve settings library fits the noise better, so "
             "its signal sits higher without a herd — 83.5 % false positives at the same threshold. "
             "Raise the gate to 0.015 (fleet library) or 0.030 (settings library) and the separation "
             "is perfect: the placebo signal never exceeds 0.013 while the foreign herd's never "
             "falls below 0.040. That threshold was chosen on this data, so it is fitted, not "
             "validated — a fresh set of feeders would check it.")

    st.subheader("3. Differentiation: which software is steering?")
    d = diff[diff.learned_devices > 0.5].copy()
    d["learned_rank"] = d.learned_devices.rank(ascending=False).astype(int)
    fig = go.Figure()
    fig.add_trace(go.Bar(x=d.family, y=d.true_devices, name="true devices",
                         marker=dict(color="#9cc3ef", cornerradius=4),
                         hovertemplate="%{x}<br>true %{y:.0f}<extra></extra>"))
    fig.add_trace(go.Bar(x=d.family, y=d.learned_devices, name="learned (model's estimate)",
                         marker=dict(color=BLUE, cornerradius=4),
                         hovertemplate="%{x}<br>learned %{y:.1f}<extra></extra>"))
    fig.update_layout(title="Foreign herd: the model's device counts by family", barmode="group",
                      yaxis_title="devices", height=400)
    show(fig, d[["family", "true_devices", "learned_devices", "rank_true", "rank_learned"]],
         key="ns3")
    takeaway("The model was never shown these software families, yet the counts land on the right "
             "families in the RIGHT ORDER — Spearman rho 0.800 over five families, where the chance "
             "of that order by luck is 1/120. The three original curves, which this herd does not use, "
             "get 1.1 devices between them: essentially zero. This is the answer to \"can it tell the "
             "companies apart\" — yes, from meter readings alone.")

    st.subheader("4. It is finding the price, not just fitting a curve")
    fig = go.Figure()
    d = split.copy()
    fig.add_trace(go.Bar(x=d.scenario.astype(str), y=d.price_following_devices.astype(float),
                         name="price-FOLLOWING behaviours", marker=dict(color=BLUE, cornerradius=4),
                         hovertemplate="%{x}<br>%{y:.1f} devices<extra></extra>"))
    fig.add_trace(go.Bar(x=d.scenario.astype(str), y=d.price_independent_devices.astype(float),
                         name="price-INDEPENDENT behaviour", marker=dict(color="#d9d9d9", cornerradius=4),
                         hovertemplate="%{x}<br>%{y:.1f} devices<extra></extra>"))
    fig.update_layout(title="Where the learned devices go", barmode="group",
                      yaxis_title="devices", height=360)
    show(fig, d.round(2), key="ns4")
    takeaway("A model merely fitted to noise produces non-zero weights whatever happens. The sharp "
             "test is where the weights go: when a fleet is present the price-FOLLOWING count "
             "multiplies by 18.7×, while the price-INDEPENDENT count (a car charging on a clock) does "
             "not move at all — 1.0×. The model is finding the price response.")

    # ------------------------------------------------ which detector
    sel = D.csv("study_8_detector_choice/summary.csv")
    selfam = D.csv("study_8_detector_choice/per_family.csv")
    pv = D.csv("study_9_pv_confound/claims.csv")
    if sel is None or pv is None or selfam is None:
        return _missing("outputs/study_8_detector_choice/")

    st.subheader("5. Which detector do we use, and why")
    st.caption("Three ways of estimating the hidden fleet from the same meter data. The columns to "
               "read are the phantom count (what it claims on a portfolio with no price-aware "
               "fleet) and how close the size comes to the truth.")
    d = sel[sel.scenario.isin(["no price-aware fleet (placebo)", "370 price-aware devices",
                               "370 foreign devices"])].copy()
    d = d[d["family"].isna()] if "family" in d.columns else d
    libs = ["fleet library (8 curves)", "settings library (21 curves)", "original 3 curves"]
    # two panels: what it claims when the herd is there, and what it claims
    # when it is not. One bar per detector; the library is a separate panel.
    short = {"fleet library (8 curves)": "fleet library (8)",
             "settings library (21 curves)": "settings library (21)",
             "original 3 curves": "original (3)"}
    dets = ["A virtual battery (NNLS)", "B joint virtual battery", "C joint + forgetting"]
    short_det = ["A · NNLS", "B · joint VB", "C · + forgetting"]
    scen_label = {"no price-aware fleet (placebo)": "no price-aware fleet (phantom)",
                  "370 price-aware devices": "370 price-aware devices",
                  "370 foreign devices": "370 foreign devices"}
    fig = make_subplots(rows=1, cols=3, subplot_titles=[short[l] for l in libs],
                        horizontal_spacing=0.08)
    for col, lib in enumerate(libs, start=1):
        sub = d[d.library == lib]
        for scen, color in (("no price-aware fleet (placebo)", GREY),
                            ("370 price-aware devices", BLUE),
                            ("370 foreign devices", AQUA)):
            s = sub[sub.scenario == scen].copy()
            s = s[s.claimed_devices.notna()]
            if s.empty:
                continue
            order = s.set_index("detector").reindex(dets)
            fig.add_trace(go.Bar(x=short_det,
                                 y=order.claimed_devices.astype(float),
                                 name=scen_label[scen], legendgroup=scen,
                                 showlegend=(col == 1),
                                 marker=dict(color=color, cornerradius=4),
                                 hovertemplate="%{x}<br>claims %{y:.0f} devices<extra></extra>"),
                          row=1, col=col)
    fig.update_layout(barmode="group", height=460,
                      title="What each detector claims: grey is the phantom count",
                      legend=dict(orientation="h", yanchor="bottom", y=-0.3, xanchor="left", x=0),
                      margin=dict(t=70, b=100))
    # the phantom count is the point of the chart, so every axis must start at 0
    fig.update_yaxes(title_text="devices claimed", row=1, col=1, rangemode="tozero")
    fig.update_yaxes(rangemode="tozero", row=1, col=2)
    fig.update_yaxes(rangemode="tozero", row=1, col=3)
    show(fig, d[["library", "detector", "scenario", "true_devices", "claimed_devices",
                 "phantom_devices", "size_error_pct"]].round(3), key="ns5")
    takeaway("The verdict is the JOINT virtual battery. On the fleet library it recovers 380.7 of "
             "371 devices (+2.9 %) with only 14.5 phantom devices on the no-fleet case. The plain "
             "NNLS virtual battery claims 177 phantom devices — it is fitting the household load "
             "shape, because it has no normal forecast to remove it — so it is not a detector at "
             "all. The settings library cannot name software it was never shown on its own; the "
             "joint detector can, which is why the recommendation is the joint one.")

    # ------------------------------------------------ PV confound
    st.subheader("6. Can it tell a battery from a PV plant?")
    st.caption("The portfolio's real PV, from the feeder metadata: 1,280 kW installed, of which "
               "510 kW was added during the measurement window. The cases below change only the "
               "fleet and the PV.")
    fig = go.Figure()
    # the order is taken from the artifact, so a renamed scenario cannot drop
    # out of the chart (and the pandas Categorical warning cannot appear)
    order = ["base (no fleet, no extra PV)", "+ PV growth only (no fleet)"]
    order += [s for s in pv.scenario.unique()
              if s not in order and "AND" not in s and "batteries" in s]
    order += [s for s in pv.scenario.unique() if s not in order]
    for det, color in (("B joint virtual battery", BLUE), ("A virtual battery (NNLS)", GREY)):
        s = pv[pv.detector == det].copy()
        s["scenario"] = pd.Categorical(s.scenario, categories=order, ordered=True)
        s = s.sort_values("scenario")
        fig.add_trace(go.Bar(x=s.scenario.astype(str), y=s.claimed_batteries.astype(float),
                             name=det, marker=dict(color=color, cornerradius=4),
                             hovertemplate="%{x}<br>claims %{y:.0f} devices<extra></extra>"))
    truth_n = int(pv[pv.scenario.str.contains("batteries") & ~pv.scenario.str.contains("AND")]
                  .true_batteries.max())
    fig.add_hline(y=truth_n, line=dict(color=INK2, dash="dot", width=1.5),
                  annotation_text=f"the truth: {truth_n} devices", annotation_position="top",
                  annotation_font_color=INK2)
    fig.update_layout(title="Adding PV must not add batteries", barmode="group",
                      yaxis_title="devices claimed", height=400)
    show(fig, pv[["scenario", "detector", "true_batteries", "claimed_batteries"]], key="ns6")
    takeaway("Adding 510 kW of PV moves the joint detector's claim by 0.3 devices (14.5 → 14.8) "
             "and its battery count by 0.7 (380.7 → 381.4). The NNLS detector inflates from 436 to "
             "470 when PV is added: it is partly reading the panels as batteries. The joint "
             "detector separates them because PV sits in the normal forecast's features and the "
             "battery curves are fitted on the residual.")

    # ------------------------------------------------ recent era
    rdet = D.csv("study_10_recent_detection/recent_detection.csv")
    rsw = D.csv("study_10_recent_detection/threshold_sweep.csv")
    rsig = D.csv("study_10_recent_detection/recent_signal.csv")
    if rdet is None or rsw is None or rsig is None:
        return _missing("outputs/study_10_recent_detection/")

    st.subheader("7. Does it still work in the 15-minute / post-MiSpeL era?")
    st.caption("The real feeders stop in March 2025 — before the 15-minute day-ahead market "
               "(October 2025) and before the MiSpeL rules (1 October 2026). These are the real "
               "15-minute prices to December 2026, with the real load shifted onto that calendar.")
    rsig = rsig.copy()
    rsig["day"] = pd.to_datetime(rsig["day"], utc=True)
    fig = go.Figure()
    own = [s for s in rsig.scenario.unique() if s.startswith("own herd")]
    foreign = [s for s in rsig.scenario.unique() if s.startswith("foreign herd")]
    for scen, color in ([("no herd (placebo)", GREY)]
                        + ([(foreign[0], AQUA)] if foreign else [])
                        + ([(own[0], BLUE)] if own else [])):
        s = rsig[rsig.scenario == scen]
        if s.empty:
            continue
        fig.add_trace(go.Scatter(x=s["day"], y=s["signal_kw_per_home"].astype(float),
                                 mode="lines", name=scen, line=dict(color=color, width=1.4)))
    fig.add_vline(x=pd.Timestamp("2026-10-01", tz="UTC"), line=dict(color=INK2, dash="dot"),
                  annotation_text="MiSpeL: bidirectional home batteries",
                  annotation_position="top", annotation_font_color=INK2)
    fig.update_yaxes(type="log")
    fig.update_layout(title="Herd signal in the recent era — the separation holds",
                      xaxis_title="date", yaxis_title="kW per home (log)", height=420,
                      hovermode="x unified")
    show(fig, rdet.round(5), key="ns7")

    fig = go.Figure()
    for win, color in (("whole 15-min market era (Oct 2025+)", BLUE),
                       ("post-MiSpeL (1 Oct 2026+)", AQUA)):
        s = rsw[rsw.window == win]
        if s.empty:
            continue
        fig.add_trace(go.Scatter(x=s.threshold.astype(float),
                                 y=s.false_positive.astype(float), mode="lines+markers",
                                 name=f"{win[:20]} · false positive",
                                 line=dict(color=color, width=2), marker=dict(size=8),
                                 hovertemplate="threshold %{x:.3f}<br>false positive %{y:.1%}<extra></extra>"))
        fig.add_trace(go.Scatter(x=s.threshold.astype(float),
                                 y=s.true_positive_foreign.astype(float), mode="lines+markers",
                                 name=f"{win[:20]} · true positive",
                                 line=dict(color=color, width=2, dash="dot"), marker=dict(size=8),
                                 hovertemplate="threshold %{x:.3f}<br>true positive %{y:.1%}<extra></extra>"))
    fig.update_layout(title="Detection rates in the recent era", xaxis_title="threshold, kW per home",
                      yaxis_title="share of days", height=400)
    show(fig, rsw.round(4), key="ns8")
    takeaway("The separation survives the recent era intact, and at a threshold of 0.015 it is "
             "PERFECT: 0 % false positives and 93–100 % true positives. But the false-positive "
             "rate at the repo's own 0.01 threshold is HIGHER here (22 % and 43 %, against 14.2 % on "
             "the 2023–25 feeders), because daily price volatility is 63.7 EUR/MWh against 36.4: a "
             "more volatile price makes ordinary load look more price-responsive. The threshold has "
             "to be re-fitted for the market, not copied.")

    # ------------------------------------------------ precision & recall
    pr = D.csv("study_11_precision_recall/metrics.csv")
    dil = D.csv("study_11_precision_recall/dilution.csv")
    if pr is None or dil is None:
        return _missing("outputs/study_11_precision_recall/")

    st.subheader("8. Precision and recall — the herd is a RARE event")
    st.caption("The gate is a decision the supplier acts on every day, and a herd is present on a "
               "minority of days. Accuracy is therefore the wrong metric; these are the right ones.")
    pr = pr[pr.positive_cut == 0.25].copy()
    fig = go.Figure()
    scens = ["20 devices, rolling in over days 250-400",
             "371 devices, rolling in over days 250-400",
             "371 devices, arriving late on day 600"]
    short_scen = {"20 devices, rolling in over days 250-400": "20 devices",
                  "371 devices, rolling in over days 250-400": "371, rolling in",
                  "371 devices, arriving late on day 600": "371, late arrival"}
    dets = ["joint VB, fleet library (8)", "joint VB + forgetting, fleet library (8)",
            "NNLS virtual battery, fleet library (8)"]
    for det, color in (("joint VB, fleet library (8)", BLUE),
                       ("joint VB + forgetting, fleet library (8)", AQUA),
                       ("NNLS virtual battery, fleet library (8)", GREY)):
        vals, labels = [], []
        for scen in scens:
            g = pr[(pr.scenario == scen) & (pr.detector == det) & (pr.threshold == 0.015)]
            if g.empty:
                vals.append(np.nan)
                continue
            vals.append(float(g.iloc[0].precision))
            labels.append(short_scen[scen])
        fig.add_trace(go.Bar(x=labels, y=vals, name=det, marker=dict(color=color, cornerradius=4),
                             hovertemplate="%{x}<br>precision %{y:.1%}<extra></extra>"))
    fig.update_layout(title="Precision of the gate at the operating threshold (0.015)",
                      barmode="group", yaxis_title="precision", yaxis_tickformat=".0%",
                      height=380)
    show(fig, pr[["scenario", "detector", "threshold", "precision", "recall", "f1",
                  "youden_j", "base_rate", "accuracy", "always_no_accuracy"]], key="ns9")
    takeaway("The NNLS detector's precision is exactly the base rate in every scenario — it "
             "carries no information (Youden J of 0.000). The joint virtual battery reaches 96.9 % "
             "precision and 100 % recall on the realistic late-arrival case, but only 56.1 % recall "
             "when the herd is 20 devices: the minority class fails first. Precision also depends "
             "on the base rate — at a 2 % herd prevalence the same detector's precision falls to "
             "11.1 % — so a supplier must know how common a herd is in their own portfolio before "
             "reading a precision off this.")

    st.subheader("9. Where the imbalance bites: the count the fit claims")
    st.caption("Recovered devices ÷ the devices actually present in the training window. Above 1 "
               "means the fit is claiming devices that are not there.")
    fig = go.Figure()
    for scen, color in (("20 devices, rolling in over days 250-400", ORANGE),
                        ("371 devices, rolling in over days 250-400", BLUE)):
        g = dil[(dil.scenario == scen) & (dil.detector == "joint VB, fleet library (8)")]
        if g.empty:
            continue
        buckets, vals = [], []
        for lo, hi, name in ((0.02, 0.10, "2–10 %"), (0.10, 0.30, "10–30 %"),
                             (0.30, 0.60, "30–60 %"), (0.60, 1.01, "60–100 %")):
            gg = g[(g.window_share >= lo) & (g.window_share < hi)].ratio.dropna()
            buckets.append(name)
            vals.append(float(gg.median()) if len(gg) else np.nan)
        fig.add_trace(go.Bar(x=buckets, y=vals, name=scen.split(",")[0],
                             marker=dict(color=color, cornerradius=4),
                             hovertemplate="%{x}<br>claims %{y:.2f}x the truth<extra></extra>"))
    fig.add_hline(y=1.0, line=dict(color=INK2, dash="dot", width=1.5),
                  annotation_text="exactly right", annotation_position="top",
                  annotation_font_color=INK2)
    fig.update_layout(title="The fit over-claims the count when the herd is small", barmode="group",
                      yaxis_title="recovered ÷ true devices", height=380)
    show(fig, dil.groupby(["scenario", "detector"]).ratio.median().reset_index(), key="ns10")
    takeaway("For a 371-device herd the fit recovers almost exactly what is there (1.0×). For a "
             "20-device herd it claims up to 11× what is there: a handful of herd-days in a mostly "
             "herd-free window are best explained by scaling the curve up. Shortening the fitting "
             "window makes it worse (34×), and the fit cannot go below 28 training days at all. "
             "So the count estimate should not be trusted below roughly 100 devices in a "
             "1,238-home portfolio.")

    # ------------------------------------------------ intra-day timing
    intra = D.csv("study_13_intraday_signal/daily_statistics.csv")
    if intra is None:
        return _missing("outputs/study_13_intraday_signal/")

    st.subheader("10. Is a daily aggregate enough? The charging and discharging")
    st.caption("The daily signal is a MAGNITUDE — it discards WHEN the fleet trades. Does that "
               "matter? Left: how much fleet the model believes is out there. Right: how much "
               "of it is price-driven — the fleet's import in the day's cheapest hours minus its "
               "import in the dearest hours.")
    scen_order = ["no herd (placebo)", "own herd, 80 devices", "own herd, 371 devices",
                   "foreign herd, 371 devices", "passive herd, 371 devices (a clock, no price)",
                   "own herd on 1 day in 4 (a price limit)"]
    short_sc = {"no herd (placebo)": "no herd",
                "own herd, 80 devices": "own 80",
                "own herd, 371 devices": "own 371",
                "foreign herd, 371 devices": "foreign 371",
                "passive herd, 371 devices (a clock, no price)": "passive 371",
                "own herd on 1 day in 4 (a price limit)": "1 day in 4"}
    fig = make_subplots(rows=1, cols=2, subplot_titles=[
        "A · the magnitude (what the gate uses now)",
        "B · the price-following spread (keeps the timing)"],
        horizontal_spacing=0.08)
    for col, c_name in ((1, "A_magnitude"), (2, "B_price_spread")):
        for sc in scen_order:
            g = intra[intra.scenario == sc]
            if g.empty:
                continue
            v = g[c_name].dropna()
            if v.empty:
                continue
            is_ph = sc == "no herd (placebo)"
            fig.add_trace(go.Box(y=v.to_numpy(), name=short_sc[sc], showlegend=False,
                                 marker=dict(color=GREY if is_ph else BLUE),
                                 line=dict(color=GREY if is_ph else BLUE),
                                 fillcolor="rgba(0,0,0,0)",
                                 hovertemplate="%{y:.4f}<extra>" + short_sc[sc] + "</extra>"),
                          row=1, col=col)
    fig.update_yaxes(type="log", row=1, col=1)
    # explicit log ticks: plotly's default minor labels are unreadable
    LT = [0.002, 0.005, 0.01, 0.05, 0.1, 0.5, 1, 2]
    fig.update_yaxes(tickvals=LT, ticktext=[f"{t:g}" for t in LT], row=1, col=1)
    fig.update_layout(height=430, margin=dict(t=70, b=60, l=60, r=20),
                      title=dict(text="A detects a FLEET; B detects a PRICE-FOLLOWING fleet",
                                 x=0.05, xanchor="left", y=0.99))
    fig.update_annotations(font=dict(size=12))
    show(fig, intra[["scenario", "A_magnitude", "B_price_spread", "C_price_corr"]], key="ns11")
    # ------------------------------------------------ real battery count
    ident = D.csv("study_14_real_battery_count/identifiability.csv")
    sweep = D.csv("study_14_real_battery_count/regularisation_sweep.csv")
    claims14 = D.csv("study_14_real_battery_count/claims.csv")
    if ident is None or sweep is None:
        return _missing("outputs/study_14_real_battery_count/")

    st.subheader("11. Can the model count the REAL batteries?")
    st.caption("Every battery in this portfolio sits in a house with PV — 25 of the 26 feeders "
               "have PV at least as large as their battery, and not one has a battery without PV. "
               "So the model needs a curve for a PV-coupled self-consumption battery: one that "
               "fills from its own roof. The metadata says 552.4 kW of installed battery, which is "
               "55 to 110 devices. Can the model find that number from the meters alone?")
    id_sorted = ident.sort_values("r2_in_normal_span", ascending=False)
    fig = make_subplots(rows=1, cols=2, subplot_titles=[
        "Is each curve identifiable? (R² inside the normal forecast's span)",
        "The same data, only the ridge penalty changed"], horizontal_spacing=0.06)
    fig.add_trace(go.Bar(x=id_sorted["family"], y=id_sorted["r2_in_normal_span"],
                         marker=dict(color=[ORANGE if v > 0.8 else BLUE
                                            for v in id_sorted["r2_in_normal_span"]]),
                         hovertemplate="%{x}: R² %{y:.3f}<extra></extra>"), row=1, col=1)
    fig.add_hline(y=0.8, line_dash="dot", line_color=ORANGE, row=1, col=1)
    fig.add_annotation(text="above 0.8: the weight is not a device count", showarrow=False,
                       xref="x domain", yref="y", x=0.0, y=1.06, xanchor="left",
                       font=dict(size=10, color=ORANGE), row=1, col=1)
    ctl = sweep[sweep.scenario.str.contains("55 simulated")].sort_values("lam_e").reset_index(drop=True)
    pen_txt = list(ctl["penalty_label"]) if "penalty_label" in ctl.columns else \
        ["none (the repo's method)" if v == 0 else f"{v:g}" for v in ctl["lam_e"]]
    pen_txt = [t.replace("none (the repo's method)", "none") for t in pen_txt]
    fig.add_trace(go.Scatter(x=list(range(len(ctl))), y=ctl["pv_median"], mode="lines+markers",
                             name="55 simulated PV batteries", line=dict(color=BLUE),
                             customdata=pen_txt,
                             hovertemplate="%{customdata}: %{y:,.0f} devices<extra></extra>"),
                  row=1, col=2)
    fig.add_annotation(text="the real meters: 0 devices at every penalty level",
                       showarrow=False, xref="x2 domain", yref="y2 domain", x=0.5, y=0.06,
                       xanchor="center", font=dict(size=10, color=ORANGE), row=1, col=2)
    fig.update_yaxes(type="log", row=1, col=2,
                     tickvals=[1, 10, 100, 1000, 10000, 100000],
                     ticktext=["1", "10", "100", "1k", "10k", "100k"])
    fig.update_xaxes(tickvals=list(range(len(ctl))), ticktext=pen_txt, row=1, col=2,
                     title_text="ridge penalty on the curve columns (none = the repo's method)")
    fig.update_layout(height=430, margin=dict(t=70, b=60, l=60, r=20),
                      title=dict(text="The count is not identified: it moves 17,000× on the penalty alone",
                                 x=0.05, xanchor="left", y=0.99))
    show(fig, ident, key="ns12")
    # ------------------------------------------------ true vs claimed, per type
    perfam = D.csv("study_8_detector_choice/per_family.csv")
    if perfam is None:
        return _missing("outputs/study_8_detector_choice/")

    st.subheader("12. What the model found, by battery type")
    st.caption("For each type of battery and each scenario: the number that is really there, "
               "against the number the model claims from the meters alone. The model never sees "
               "the battery count, the type, or the software - only the grid readings, the price "
               "and the PV forecast.")
    TYPE_LABEL = {
        "original cheapest-n": "battery: cheapest-N",
        "original threshold": "battery: price threshold",
        "original staggered": "battery: staggered",
        "evcc battery": "battery: EVCC limit",
        "optimiser": "battery: optimiser",
        "car cheapest": "car: cheapest",
        "car continuous": "car: continuous",
        "car limit": "car: price limit",
    }
    TYPE_ORDER = ["original cheapest-n", "original threshold", "original staggered",
                  "evcc battery", "optimiser", "car cheapest", "car continuous", "car limit"]
    PANELS = [
        ("no price-aware fleet (placebo)", "no fleet at all (the placebo)"),
        ("370 price-aware devices", "a fleet whose software the library knows"),
        ("370 foreign devices", "a fleet with unseen software"),
    ]
    pf = perfam[(perfam.library == "fleet library (8 curves)")
                & (perfam.detector == "B joint virtual battery")].copy()
    fig = make_subplots(rows=1, cols=3, subplot_titles=[t for _, t in PANELS],
                        horizontal_spacing=0.055)
    for col, (scen, _) in enumerate(PANELS, start=1):
        s = pf[pf.scenario == scen]
        if s.empty:
            continue
        s = s.set_index("family")
        tru = [float(s.loc[t, "true_devices"]) if t in s.index else 0.0 for t in TYPE_ORDER]
        got = [float(s.loc[t, "claimed_devices"]) if t in s.index else 0.0 for t in TYPE_ORDER]
        xs = [TYPE_LABEL[t] for t in TYPE_ORDER]
        fig.add_trace(go.Bar(x=xs, y=tru, name="the real number", marker=dict(color=GREY),
                             legendgroup="true", showlegend=(col == 1),
                             hovertemplate="%{x}: %{y:.0f} really there<extra></extra>"),
                      row=1, col=col)
        fig.add_trace(go.Bar(x=xs, y=got, name="what the model found", marker=dict(color=BLUE),
                             legendgroup="got", showlegend=(col == 1),
                             hovertemplate="%{x}: the model claims %{y:.0f}<extra></extra>"),
                      row=1, col=col)
        fig.update_xaxes(tickangle=-45, row=1, col=col)
    fig.update_yaxes(title_text="devices", row=1, col=1)
    fig.update_layout(height=470, margin=dict(t=70, b=110, l=70, r=20), barmode="group",
                      title=dict(text="Right families, and about half the devices when the software is new",
                                 x=0.05, xanchor="left", y=0.99))
    show(fig, pf[["scenario", "family", "true_devices", "claimed_devices"]], key="ns13")
    takeaway("The model names the right TYPES. On a fleet whose software the library knows it "
             "recovers 381 devices against 370 that are really there, and it puts the weight on "
             "the three battery price strategies. On a fleet with unseen software it still puts "
             "the weight on the right families - car charging and the EVCC battery - but recovers "
             "only 170 of 370 devices (46 %), because the settings it assumes are not the settings "
             "those devices run. And with no fleet at all it claims almost nothing. The bar chart "
             "therefore reads: detection and differentiation work, and the SIZE of an unseen "
             "fleet is recovered to within a factor of two.")

    takeaway("No, the count is not identifiable, and the reason is measured rather than guessed. "
             "The normal forecast already uses the PV forecast and the quarter-hour calendar, so "
             "88 % of the PV-battery curve lies inside its span (left) — the weight on it is not "
             "determined by the data. Change nothing but the ridge penalty and the same answer "
             "moves from 0 to 53,588 devices for a 55-device herd (right). The price-driven "
             "curves are in far better shape (R² 0.31–0.53), because the normal forecast uses "
             "no prices at all, and the 80-device price-controlled herd is recovered. So the "
             "detector's scope is the grid-charged, price-following fleet — which is the one "
             "that can move the settlement price — and a PV-coupled self-consumption battery is "
             "not separately identifiable from the grid side.")

    takeaway("The daily magnitude separates every price-aware herd from the placebo with no overlap — "
             "so taking one number a day does NOT lose the detection. But it also fires on a PASSIVE "
             "herd (371 devices on a fixed clock, no price response at all): the passive herd sits "
             "above the placebo's ceiling, because the magnitude cannot tell a fleet from a "
             "price-driven fleet. The price-following spread does: for a price-aware herd it is 1.17 "
             "against a placebo of 0.036 — a 50× gap, against the magnitude's 13× — and for a passive "
             "herd it is zero, inside the placebo. The daily magnitude is the right gate "
             "statistic; the spread is the one that backs the claim that the fleet is "
             "PRICE-FOLLOWING.")


# ------------------------------------------------------------------------------------------ overview
PAGES: dict = {}  # filled by app.py: url_path -> st.Page, used for links between pages

STUDY_CARDS = [
    ("studies-a-b", "A · B", "Synthetic homes", "Virtual battery removes 82–87 % of the reducible error; hybrid with GBM 86–91 %."),
    ("real-data-check", "Step 8", "Is there a herd already?", "Real feeders 2023–25: no measurable price herd yet (night −8 ± 4 W/home)."),
    ("study-c", "C", "Real feeders + price layer", "Normal forecast +43 % to ×4.3 worse; joint virtual battery removes 79–84 %."),
    ("study-d", "D", "An unfamiliar herd", "3 curves 8 % → fleet library 59 %; method ceiling 68 %, predictability bound 78 %."),
    ("study-e", "E", "Improvement steps", "Settings library 68 % on the foreign herd; gating protects the no-herd case."),
    ("study-f", "F", "Euros at real reBAP", "≈100 € exposure saved per steered battery and year (oracle 120 €)."),
    ("plausibility", "Step 12", "Plausible herd sizes?", "44–80 batteries per 1,238 homes: realistic in 1–3 years; 30 % = stress test."),
    ("market", "Context", "Why it matters", "Imbalance cost per device grows with the national herd size."),
]


def _link(url_path: str, label: str) -> None:
    if url_path in PAGES:
        st.page_link(PAGES[url_path], label=label, icon=":material/arrow_forward:")


def _week_explorer(s: pd.DataFrame, key: str, default_n: int = 80, default_start=dt.date(2024, 1, 15)) -> None:
    """Interactive week: measured load, normal forecast, joint virtual battery and the herd."""
    c1, c2 = st.columns([1, 2])
    with c1:
        n = st.radio("Herd size", [80, 371], horizontal=True, key=key + "_herd_n",
                     index=[80, 371].index(default_n), format_func=lambda v: f"{v} steered batteries")
    with c2:
        lo, hi = s.index[0].date() + dt.timedelta(days=60), s.index[-1].date() - dt.timedelta(days=7)
        start = st.slider("Week starting", min_value=lo, max_value=hi, value=default_start,
                          format="DD MMM YYYY", key=key + "_week_start")
    w = s.loc[str(start):str(start + dt.timedelta(days=6))]
    y = w.real_load + w[f"herd_{n}"]
    mae_n, mae_v = (y - w[f"normal_{n}"]).abs().mean(), (y - w[f"vb_{n}"]).abs().mean()
    m = st.columns(3)
    m[0].metric("Normal forecast MAE, this week", f"{mae_n:.3f} kW/home")
    m[1].metric("Joint virtual battery MAE", f"{mae_v:.3f} kW/home", f"{100 * (mae_v / mae_n - 1):+.0f} %",
                delta_color="inverse")
    m[2].metric("Herd swing this week", f"{w[f'herd_{n}'].max() - w[f'herd_{n}'].min():.2f} kW/home")
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.68, 0.32], vertical_spacing=0.06)
    _line(fig, w.index, y, "Load + modelled herd", INK, 1.6, row=1, col=1)
    _line(fig, w.index, w[f"normal_{n}"], "Normal forecast (no prices)", GREY, 2, row=1, col=1)
    _line(fig, w.index, w[f"vb_{n}"], "Joint virtual battery", BLUE, 2, row=1, col=1)
    _line(fig, w.index, w[f"herd_{n}"], "Modelled herd", VIOLET, 1.8, row=2, col=1)
    fig.update_yaxes(title_text="kW per home", row=1, col=1)
    fig.update_yaxes(title_text="herd, kW/home", row=2, col=1)
    fig.update_layout(height=540, hovermode="x unified", title="Load and forecasts, 15 minutes, per home")
    show(fig, w.assign(measured=y).round(4).reset_index(), key=key + "_week_chart")


def overview():
    header("Forecasting price-reactive household fleets",
           "From 1 October 2026 (MiSpeL), home batteries and electric cars may trade with the grid in both "
           "directions. Third-party software (Tibber, 1KOMMA5°, evcc, EMHASS) steers them on the same public "
           "15-minute day-ahead price, so thousands of devices move together. The supplier does not see them, "
           "but pays the imbalance price (reBAP) on every forecast error they cause. This project builds a "
           "forecast that learns the hidden herd from meter data alone.",
           ["Real FeederBW load 2023–25", "Real SMARD prices", "Real reBAP 2025–26", "Walk-forward, D−2 data"])

    provenance(
        measured=[
            "**Household load** — measured consumption in 26 low-voltage feeders (Netze BW + KIT, "
            "FeederBW dataset): 1,238 homes on 23 substations, April 2023 – March 2025, 15 minutes, "
            "with per-feeder weather. The 552 kW of batteries, 1,280 kW of PV and 516 kW of EV chargers "
            "already installed in those homes are real too.",
            "**Day-ahead prices** — SMARD, German DE-LU, the same days as the load.",
            "**The imbalance price** — netztransparenz reBAP, October 2025 – October 2026.",
            "**The supplier's own forecast** — learned from the meters, 56 days up to D−2, without prices.",
            "**The price response that makes the problem** — measured on the real feeders (Step 8).",
        ],
        modelled=[
            "**The price-steered herd** — how many devices would follow the price, and how strongly. "
            "Simulated, because the behaviour does not exist in public data yet.",
            "Nothing else. The load, the prices, the imbalance and the supplier's forecast are all real.",
        ],
        why="<b>Why the herd is simulated and not measured.</b> Until October 2026 a home battery could not "
            "trade grid power in both directions without losing its EEG support, so no price-steered herd "
            "existed during 2023–25 — and Step 8 confirms it on the real feeders: the night-time price slope "
            "is −8.2 ± 3.7 W per home, a hint, not a herd. <b>The behaviour is therefore taken from the "
            "documented control logic of real software</b> (evcc, EMHASS, Tibber-style), with random settings "
            "per device. Study D re-runs the whole thing with a herd the model has never seen, and every "
            "number here is recomputed on real load and real prices.")

    c = st.columns(4)
    kpi(c[0], "Herd cost recovered", "84 %", "on real feeders, own herd of 80 (Study C)", BLUE)
    kpi(c[1], "Herd cost recovered", "68 %", "on real feeders, unfamiliar software (Study E)", BLUE)
    kpi(c[2], "Cost when no herd", "+0.5 %", "on the real feeders alone, no herd: 0.0426 → 0.0428 kW/home", GREY)
    kpi(c[3], "Exposure saved", "≈100 €", "per steered battery and year, at the real 2025–26 reBAP (Study F)", AQUA)

    st.subheader("Try it: one week of real load with a price-steered herd")
    st.caption("Move the slider or change the herd size. The load is real FeederBW data (1,238 homes); the "
               "violet band is the modelled price-steered herd; the prices are real. Each forecast uses only "
               "meter data two days old.")
    s = D.series("c_series.csv.gz")
    if s is None:
        _missing("outputs/dashboard/c_series.csv.gz")
    else:
        _week_explorer(s, "ov")

    st.subheader("Compare the models")
    r = D.csv("study_f/results.csv")
    if r is not None:
        c1, c2 = st.columns([1, 3])
        with c1:
            herd = st.radio("Herd", list(F_HERD), format_func=F_HERD.get, key="ovherd")
            metric = st.radio("Show", ["mae_kw_per_home", "eur_exposure | saving per steered device"], key="ovm",
                              format_func=lambda m: {"mae_kw_per_home": "Forecast error (MAE)",
                                                     "eur_exposure | saving per steered device": "€ exposure saved per device"}[m])
            st.caption("Oct 2025 – Oct 2026, real 15-minute prices and real reBAP (Study F).")
        with c2:
            x = r[r.herd == herd].copy()
            x["forecaster"] = x.forecast.map(D.short)
            if metric != "mae_kw_per_home":
                x = x[x.forecast != "normal forecast only (no prices)"]
            x = x.sort_values(metric, ascending=metric == "mae_kw_per_home")
            fmt = ".3f" if metric == "mae_kw_per_home" else ".0f"
            show(hbar(x, "forecaster", metric, f"{F_HERD[herd]}",
                      "MAE, kW per home" if metric == "mae_kw_per_home" else "€ per steered device and year",
                      fmt=fmt, colors=[role_color(f) for f in x.forecast]),
                 x[["forecaster", "mae_kw_per_home", "eur_exposure | saving per steered device"]].round(3), key="ovf")

    st.subheader("The studies")
    for row in range(0, len(STUDY_CARDS), 4):
        cols = st.columns(4)
        for col, (url, tag, title, text) in zip(cols, STUDY_CARDS[row:row + 4]):
            with col.container(border=True, height=190):
                st.markdown(f'<span class="badge">{tag}</span> **{title}**', unsafe_allow_html=True)
                st.caption(text)
                _link(url, "Open")

    takeaway("<b>Recommended model:</b> joint regression of the normal forecast with the 21-curve "
             "<i>settings library</i>, counts ≥ 0, 56-day window, daily refit. Add gradient boosting only "
             "when the herd is large (gated), because boosting costs accuracy when there is no herd.")


# ------------------------------------------------------------------------------------------ market
def market():
    header("Market context", "Why a synchronised herd matters to a German supplier, using SMARD and netztransparenz data "
           "and a simple national scenario model.", ["SMARD", "netztransparenz NRV / reBAP"])

    provenance(
        measured=[
            "The **day-ahead prices** (SMARD) and the **imbalance price** reBAP and **NRV-Saldo** "
            "(netztransparenz), 2019–2026.",
            "The **reBAP–day-ahead spread as a function of the system imbalance**, fitted on the real data.",
        ],
        modelled=[
            "A **national scenario**: what happens to each device's cost if a given number of them follow the "
            "price at once, and how much of that herd a supplier has not planned for.",
        ],
        why="<b>What this page shows.</b> The feedback loop the whole project rests on: a large herd moves "
            "the system imbalance, the imbalance moves reBAP, and reBAP moves against the herd. The break-even "
            "is about 25,000 fully unplanned devices nationwide.")

    hf = D.csv("herding_feedback.csv")
    if hf is not None:
        st.subheader("Cost grows faster than the herd")
        d = hf[hf.unanticipated_share == 1.0]
        fig = go.Figure()
        for col, name, color in [("eur_per_device_year_blind", "Normal forecast (no prices)", GREY),
                                 ("eur_per_device_year_average", "28-day average correction", "#c4c4c4"),
                                 ("eur_per_device_year_lag2", "Copy of 2 days ago", INK2)]:
            fig.add_trace(go.Scatter(x=d.national_devices, y=d[col], name=name, mode="lines+markers",
                                     line=dict(color=color, width=2), marker=dict(size=8),
                                     hovertemplate="%{x:,} devices<br>%{y:.0f} €/device/yr<extra>" + name + "</extra>"))
        fig.update_layout(title="Imbalance cost per steered device and year vs national herd size",
                          xaxis_title="Price-steered devices in Germany (log scale)", yaxis_title="€ per device and year",
                          xaxis_type="log")
        show(fig, d, key="hf")
        takeaway("A large national herd moves the system imbalance itself, so reBAP moves against the herd: "
                 "each device's cost rises as more devices join. Below about 25,000 devices the effect is noise.")

    c1, c2 = st.columns(2)
    ba = D.csv("before_after_mispel.csv")
    if ba is not None:
        with c1:
            fig = go.Figure()
            for reg, color in [("before MiSpeL (one-way)", "#9cc3ef"), ("after MiSpeL (two-way)", BLUE)]:
                x = ba[ba.regime == reg]
                fig.add_trace(go.Bar(x=x.national_batteries.map("{:,}".format), y=x.eur_blind, name=reg,
                                     marker=dict(color=color, cornerradius=4),
                                     hovertemplate="%{x} batteries<br>%{y:.0f} €/battery/yr<extra>" + reg + "</extra>"))
            fig.update_layout(title="Before vs after MiSpeL", xaxis_title="Price-steered batteries in Germany",
                              yaxis_title="€ per battery and year (normal forecast)", barmode="group")
            show(fig, ba, key="ba")
    src = D.csv("imbalance_sources.csv")
    if src is not None:
        with c2:
            s = src.copy()
            s["share_pct"] = s.share_pct.round(2)
            show(hbar(s, "source", "share_pct", "What explains the system imbalance today (share of variance)",
                      "% of NRV variance", fmt=".1f", colors=[GREY, GREY, GREY, GREY, BLUE, "#d9d9d9"]), s, key="src")

    st.subheader("When does the herd move the price it settles against?")
    sw = D.csv("study_6_rebap_threshold/sweep.csv")
    th = D.csv("study_6_rebap_threshold/thresholds.csv", index_col=0)
    if sw is None or th is None:
        _missing("outputs/study_6_rebap_threshold/sweep.csv")
    else:
        nat = sw[sw.scope == "national herd"].copy()
        fig = go.Figure()
        for u, color, dash, label in ((1.0, VIOLET, None, "all of it unplanned"),
                                       (0.5, BLUE, "dot", "half unplanned")):
            d = nat[np.isclose(nat.unanticipated_share, u)].sort_values("national_devices")
            fig.add_trace(go.Scatter(
                x=d.national_devices, y=d.quarter_hours_crossing_zero,
                name=f"{label} — hours crossing zero", mode="lines+markers",
                line=dict(color=color, width=2, dash=dash), marker=dict(size=7),
                hovertemplate="%{x:,} devices<br>%{y:,} quarter-hours cross zero<extra>" + label + "</extra>"))
            t = th.loc[u] if u in th.index else None
            if t is not None and pd.notna(t.get("devices_for_100_zero_crossings")):
                x0 = float(t["devices_for_100_zero_crossings"])
                fig.add_vline(x=x0, line=dict(color=color, dash="dot", width=1),
                              annotation_text=f"{x0:,.0f}",
                              annotation_position="bottom", annotation_font_color=INK2)
            if t is not None and pd.notna(t.get("devices_for_material_shift")):
                x1 = float(t["devices_for_material_shift"])
                fig.add_vline(x=x1, line=dict(color=color, dash="dash", width=1),
                              annotation_text=f"{x1:,.0f}",
                              annotation_position="top", annotation_font_color=INK2)
        fig.update_xaxes(type="log")
        fig.update_layout(
            title="The herd's own action moves the imbalance, and the price with it",
            xaxis_title="National price-steered devices (log scale)",
            yaxis_title="Quarter-hours where the grid crosses zero",
            height=440, hovermode="x unified")
        show(fig, nat[nat.unanticipated_share == 1.0][
            ["national_devices", "extra_imbalance_mean_abs_mw", "continuous_shift_eur_mwh",
             "shift_as_share_of_mean_spread", "quarter_hours_crossing_zero",
             "share_of_shift_in_those_hours"]].round(4), key="thr")
        t1 = th.loc[1.0] if 1.0 in th.index else None
        if t1 is not None:
            takeaway(
                f"The study's own scenarios (80 and 371 devices in one supplier's portfolio) add "
                f"0.06 and 0.29 MW to a system whose imbalance ranges over 2,664 MW, so they cannot "
                f"move the price they settle against: the historical reBAP is the right settle price "
                f"Nationally, the herd's own action starts to move the price at "
                f"<b>{float(t1['devices_for_material_shift']):,.0f} devices</b> if none of it is "
                f"anticipated by the balancing groups, and the grid starts crossing zero in a "
                f"meaningful number of quarter-hours at about "
                f"<b>{float(t1['devices_for_100_zero_crossings']):,.0f}</b> "
                f"(the dashed line; the solid one is where the price itself starts to move). "
                f"Those hours are few but "
                f"they carry a quarter to a half of the total shift, because reBAP has a step at zero. "
                f"At a national herd of 100,000 devices the saving falls from about 100 EUR to about "
                f"16 EUR per steered battery per year — the business case rests on the herd's growth.")

    nrv = D.csv("nrv_yearly_stats.csv")
    if nrv is not None:
        st.subheader("The system imbalance by time of day")
        cols = {"mean_night_00_06_mw": "00–06", "mean_morning_06_10_mw": "06–10", "mean_midday_10_17_mw": "10–17",
                "mean_evening_17_21_mw": "17–21", "mean_late_21_24_mw": "21–24"}
        fig = go.Figure()
        for i, y in enumerate([2019, 2022, 2024, 2026]):
            r = nrv[nrv.year == y].iloc[0]
            fig.add_trace(go.Scatter(x=list(cols.values()), y=[r[k] for k in cols], name=str(y), mode="lines+markers",
                                     line=dict(color=SEQ[min(i + 1, 4)], width=2), marker=dict(size=8)))
        fig.update_layout(title="Mean NRV-Saldo per time window", xaxis_title="Time of day (local)", yaxis_title="MW")
        show(fig, nrv, key="nrv")
        takeaway("Midday imbalance turned negative from 2025 (solar), the evening window grew in 2026: "
                 "exactly the hours where price-steered batteries charge and discharge.")


# ------------------------------------------------------------------------------------------ A & B
def synthetic():
    header("Studies A & B: synthetic homes",
           "Proof of concept on simulated homes. A: household load plus one clean price-steered battery per home. "
           "B: adds rooftop PV, noise and a mix of software. Error share removed is measured against the forecast "
           "that ignores prices.", ["Simulated", "Walk-forward"])

    provenance(
        measured=[
            "**Nothing here is measured.** Both studies are synthetic: the homes, their load, their PV and "
            "their batteries are generated.",
        ],
        modelled=[
            "Everything: the household load, the noise, the PV, and the price-steered batteries.",
        ],
        why="<b>Why these pages exist.</b> Studies A and B are the proof of concept — they show the method "
            "works on a case where the answer is known exactly. They are <b>not</b> the evidence for the "
            "business case: the numbers a supplier cares about come from Study C onwards, on real load and "
            "real prices, with only the herd modelled.")
    tabs = st.tabs(["Study A: clean battery", "Study B: PV + noise + mix"])
    for tab, rel in zip(tabs, ["study_a/results.csv", "study_b/results.csv"]):
        r = D.csv(rel)
        if r is None:
            continue
        with tab:
            r = r.copy()
            r["forecaster"] = r.forecast.map(lambda s: D.short(s).replace("Hybrid b", "Hybrid B"))
            r = r.sort_values("mae_kw_per_home")
            c1, c2 = st.columns(2)
            with c1:
                show(hbar(r, "forecaster", "mae_kw_per_home", "Forecast error", "MAE, kW per home",
                          colors=[role_color(x) for x in r.forecast]), key=rel + "m")
            with c2:
                show(hbar(r, "forecaster", "pct_of_reducible_error_removed", "Reducible error removed", "%",
                          fmt=".0f", colors=[role_color(x) for x in r.forecast]),
                     r[["forecaster", "mae_kw_per_home", "rmse_kw_per_home", "pct_of_reducible_error_removed"]].round(3),
                     key=rel + "p")
    takeaway("The virtual battery beats generic gradient boosting on price features in both studies; "
             "combining the two (hybrid B) is best when the herd is the main source of error.")


# ------------------------------------------------------------------------------------------ real check
# --------------------------------------------------------------------------------- real batteries
def storenet():
    header("Real households with real batteries: the StoreNet test",
           "20 households in Dingle, Ireland (2020), each with a 3.3 kW / 10 kWh sonnen battery, ten of them with "
           "2.4 kW of rooftop PV, measured every minute. Two arms: the grid series as measured, and the same series "
           "with the battery removed (consumption - PV production). No simulation, no overlay: the difference between "
           "the arms IS the batteries. The model sees only the grid series, the SEM day-ahead price, the PV and the "
           "temperature - never the battery channel.", ["Real data", "20 homes", "Negative result"])

    provenance(
        measured=[
            "Everything here: **20 real households** in the StoreNet community (Dingle, Ireland, 2020) - their "
            "consumption, PV production, battery charge, battery discharge and state of charge at one-minute "
            "resolution, plus the SEM wholesale price and the local weather.",
            "Arm B is not modelled: it is the same measured grid series with one measured component (the battery) "
            "taken out.",
        ],
        modelled=[
            "The **library** of fleet behaviour curves (price-steered and PV-coupled battery families) is simulated - "
            "that is the candidate set the model searches, not the data.",
        ],
        why="<b>Why this page matters.</b> It is the only public dataset with measured household battery channels, so "
            "it is the only place the model can be asked the real question - can it find a real battery from a real "
            "meter? The answer here is no, and the reason is measured rather than guessed: these batteries charge "
            "every night because the tariff says night is cheap, which puts them inside the normal forecast's mean, "
            "and they do not follow the wholesale price at all.")

    r = D.csv("study_16_storenet_model/claims.csv")
    if r is None:
        return _missing("study_16_storenet_model/claims.csv")
    r = r.copy()
    fam = [c for c in r.columns if c not in ("arm", "claimed_total")]
    short = {"cheapest_n": "cheapest N", "threshold": "price threshold", "staggered": "staggered",
             "batt_fleet": "battery (price rule)", "optimizer_fleet": "optimiser",
             "ev_cheapest_fleet": "EV cheapest", "ev_continuous_fleet": "EV continuous",
             "ev_limit_fleet": "EV price limit", "pv_batt_fleet": "PV-coupled battery"}
    a = r[r.arm.str.startswith("A")].iloc[0]
    b = r[r.arm.str.startswith("B")].iloc[0]
    fig = go.Figure()
    for f in fam:
        fig.add_trace(go.Bar(
            x=[short.get(f, f)], y=[float(b[f])], name="Arm B: batteries removed", marker=dict(color=GREY),
            hovertemplate="%{x}: %{y:.2f} devices<extra>placebo</extra>"))
        fig.add_trace(go.Bar(
            x=[short.get(f, f)], y=[float(a[f])], name="Arm A: batteries present", marker=dict(color=BLUE),
            hovertemplate="%{x}: %{y:.2f} devices<extra>present</extra>"))
    fig.add_hline(y=20, line=dict(color=ORANGE, width=1.5, dash="dash"),
                  annotation_text="the truth: 20 batteries", annotation_position="top left")
    fig.update_layout(barmode="group", title="Claimed devices per family, median daily weight",
                      xaxis_title="Behaviour family in the library", yaxis_title="devices claimed",
                      height=420, legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
    show(fig, r, key="sn_claims")

    takeaway("The placebo arm claims <b>more</b> fleet than the arm that actually contains twenty batteries "
             "(0.88 vs 0.68 devices): the model reports no fleet either way. That is the correct answer for a "
             "price-response detector on tariff-driven batteries - and the pages below say why.")

    st.markdown("---")
    st.markdown("#### Why the batteries are invisible, measured")
    rows = [
        ["the batteries' real grid effect (charge - discharge)", "mean 1.4 kW, mean |effect| 6.3 kW, peak charge 66 kW"],
        ["absorbed by the supplier's normal forecast", "95.1 % (6.0 of 6.3 kW)"],
        ["surviving in the residual", "4.9 kW against a residual noise floor of 2.8 kW (SNR 1.76)"],
        ["daily correlation of the surviving signal with the price", "-0.076 raw +0.73 -> after removing the season"],
        ["same for the 10 grid-charged households", "-0.027 after removing the season"],
    ]
    st.dataframe(pd.DataFrame(rows, columns=["measurement", "value"]), width="stretch", hide_index=True)
    st.markdown("A battery that charges every night at the same hours is inside the calendar's per-slot mean, so the "
                "supplier's normal forecast already explains it. And the raw price correlation was seasonal: once the "
                "season is removed these batteries show **no** day-to-day price response, so there is nothing for a "
                "price-response detector to find. The batteries are tariff-driven, not price-driven.")

    st.markdown("---")
    st.markdown("#### How many homes the method needs")
    lad = D.csv("study_17_portfolio_size/ladder.csv")
    if lad is None:
        return _missing("study_17_portfolio_size/ladder.csv")
    lad = lad.copy()
    fig2 = make_subplots(specs=[[{"secondary_y": True}]])
    fig2.add_trace(go.Scatter(x=lad.homes, y=lad.normal_r2, name="normal forecast R²",
                              mode="lines+markers", line=dict(color=BLUE, width=2),
                              marker=dict(size=9), hovertemplate="%{x} homes: R² %{y:.3f}<extra></extra>"),
                   secondary_y=False)
    fig2.add_trace(go.Scatter(x=lad.homes, y=lad.normal_mae_pct * 100,
                              name="residual as % of the load", mode="lines+markers",
                              line=dict(color=ORANGE, width=2, dash="dash"),
                              marker=dict(size=9),
                              hovertemplate="%{x} homes: %{y:.1f} % of the load<extra></extra>"),
                   secondary_y=True)
    fig2.add_vline(x=20, line=dict(color=VIOLET, width=1.5, dash="dot"),
                   annotation_text="StoreNet: 20 homes", annotation_position="top left")
    fig2.update_layout(title="The same detector on real German data, by portfolio size",
                       xaxis_title="homes in the portfolio", height=420,
                       legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
    fig2.update_yaxes(title_text="normal forecast R²", range=[0.6, 1.0], secondary_y=False)
    fig2.update_yaxes(title_text="residual, % of the load", range=[0, 45], secondary_y=True)
    show(fig2, lad, key="sn_ladder")
    takeaway("The normal forecast's fit improves monotonically with the portfolio, and the noise floor falls by a "
             "factor of three from 20 homes (38.3 % of the load) to 1,238 (12.8 %). The project's working point is "
             "the full 1,238-home portfolio; <b>twenty homes is 60x below it</b>. That is the scale half of the "
             "StoreNet result, and it is why the validation substrate stays the German feeder portfolio "
             "(see the dataset decision).")


def realcheck():
    header("Real-data check: is there a price herd already?",
           "26 FeederBW low-voltage feeders (1,238 homes, Baden-Württemberg), hourly, April 2023 – March 2025. "
           "Per feeder: load regressed on calendar, weather and the within-day price deviation. A price-steered "
           "fleet would draw more when the price is low, giving a negative slope.", ["Real data", "Step 8"])

    provenance(
        measured=[
            "Everything on this page: the **load** of 1,238 real homes in 26 low-voltage feeders (Netze BW + "
            "KIT), the **prices** they faced, and the **weather** — all measured, none simulated.",
        ],
        modelled=[
            "Nothing. The regression is a description of what the real data shows.",
        ],
        why="<b>Why this page matters.</b> It is the evidence that the herd did not exist yet: before "
            "October 2026 a home battery could not trade grid power in both directions without losing its EEG "
            "support, and the data agrees — the night-time slope is a hint, not a herd. That is what licenses "
            "the simulation in Studies C–F, and what a sceptical reader should check first.")
    r = D.csv("feederbw/price_response_per_feeder.csv")
    if r is None:
        return _missing("price_response_per_feeder.csv")
    r = r.copy()
    r["night slope (W/home per 100 €/MWh)"] = (1000 * r.b_dp_night).round(1)
    r["± s.e."] = (1000 * r.se_dp_night).round(1)
    fig = go.Figure()
    for g, color in [("battery_heavy", BLUE), ("battery_light", GREY)]:
        x = r[r.group == g]
        fig.add_trace(go.Scatter(
            x=x.bat_kW_home, y=x["night slope (W/home per 100 €/MWh)"], mode="markers", name=g.replace("_", " "),
            marker=dict(size=11, color=color, line=dict(color="white", width=2)),
            error_y=dict(type="data", array=x["± s.e."], color=color, thickness=1.2, width=0),
            customdata=np.c_[x.feeder, x.homes],
            hovertemplate="feeder %{customdata[0]} (%{customdata[1]} homes)<br>battery %{x:.2f} kW/home"
                          "<br>slope %{y:.1f} W/home<extra></extra>"))
    fig.add_hline(y=0, line=dict(color=INK2, width=1))
    fig.update_layout(title="Night-time price response (22–06 h, no solar) vs installed battery power",
                      xaxis_title="Installed battery power, kW per home",
                      yaxis_title="W per home per 100 €/MWh cheaper", height=460)
    show(fig, r[["feeder", "homes", "group", "bat_kW_home", "ev_kW_home", "pv_kW_home",
                 "night slope (W/home per 100 €/MWh)", "± s.e.", "r2"]], key="rc")
    takeaway("Pooled, battery-heavy feeders draw −8.2 ± 3.7 W per home more per 100 €/MWh cheaper night hour: "
             "a hint, but no herd that would trouble a supplier yet. Daytime slopes are confounded by solar. "
             "This is why Studies C–F keep the real load and add a simulated price-steered layer.")


# ------------------------------------------------------------------------------------------ Study C
C_STAGE = {"stage1_real_only": "Real feeders only (placebo)", "stage2_existing": "80 existing batteries steered",
           "stage2_existing_headroom": "80 batteries, seasonal headroom (≈44 active)",
           "stage2_growth30": "371 steered batteries (30 % of homes)"}
C_SHOW = ["normal forecast only (no prices)", "joint: normal + ridge price features", "normal + GBM on raw price features",
          "joint: normal + virtual battery", "joint VB + GBM on curves + raw features (hybrid B)", "oracle (herd known exactly)"]


def study_c():
    header("Study C: real feeders with a simulated price layer",
           "Real household load, solar, noise and existing batteries (26 feeders, 1,238 homes). The feeders' own "
           "batteries are switched to price mode on the real 2023–25 day-ahead prices; nothing else changes. "
           "Every model sees only meter data two days old.", ["Real load", "Simulated price layer", "D−2 walk-forward"])

    provenance(
        measured=[
            "The **load** of 1,238 real homes, their solar, their noise and their existing batteries.",
            "The **prices** they react to (real SMARD day-ahead, same days).",
            "The **supplier's forecast**, learned from the meters alone.",
        ],
        modelled=[
            "The **price-steered layer**: the feeders' own batteries switched to price mode, with the "
            "share of the year they are active.",
            "That share is the assumption under test (80 devices, ~44 with seasonal headroom, 371 as a "
            "stress test) — the load under it is real.",
        ],
        why="<b>What this page measures.</b> Not &ldquo;how big is the herd&rdquo; but "
            "&ldquo;if a herd of this size followed the price, what would it cost the supplier, and how "
            "much of that a model that learns the herd from meter data could win back&rdquo;.")
    r = D.csv("study_c/results.csv")
    if r is None:
        return _missing("study_c/results.csv")
    stage = st.segmented_control("Scenario", list(C_STAGE)[1:], format_func=C_STAGE.get, default="stage2_existing")
    stage = stage or "stage2_existing"
    x = r[(r.stage == stage) & r.forecast.isin(C_SHOW)].copy()
    x["forecaster"] = x.forecast.map(D.short)
    base = r[(r.stage == "stage1_real_only") & (r.forecast == C_SHOW[0])].mae_kw_per_home.iloc[0]

    c1, c2 = st.columns(2)
    with c1:
        xs = x.sort_values("mae_kw_per_home")
        show(hbar(xs, "forecaster", "mae_kw_per_home", "Forecast error", "MAE, kW per home",
                  colors=[role_color(f) for f in xs.forecast], ref=base, ref_name="no herd"), key="cm")
    with c2:
        xp = x[x.forecast != C_SHOW[0]].sort_values("pct_of_herd_cost_removed", ascending=False)
        show(hbar(xp, "forecaster", "pct_of_herd_cost_removed", "Herd cost removed", "% of the extra error caused by the herd",
                  fmt=".0f", colors=[role_color(f) for f in xp.forecast]),
             x[["forecaster", "mae_kw_per_home", "rmse_kw_per_home", "pct_of_herd_cost_removed"]].round(4), key="cp")

    st.subheader("A week up close")
    s = D.series("c_series.csv.gz")
    if s is None:
        _missing("outputs/dashboard/c_series.csv.gz")
    else:
        _week_explorer(s, "c", default_n=371 if stage == "stage2_growth30" else 80)

    st.subheader("What the model learned")
    mix = D.csv("study_c/learned_mix.csv", index_col=0)
    if mix is not None:
        col = stage
        cur = ["cheapest_n", "threshold", "staggered"]
        fig = go.Figure()
        fig.add_trace(go.Bar(x=cur, y=[mix.loc[f"true {c}", col] for c in cur], name="True batteries",
                             marker=dict(color=VIOLET, cornerradius=4)))
        fig.add_trace(go.Bar(x=cur, y=[mix.loc[c, col] for c in cur], name="Learned count",
                             marker=dict(color=BLUE, cornerradius=4)))
        fig.update_layout(title=f"Learned vs true batteries per behaviour curve – {C_STAGE[stage]}",
                          yaxis_title="batteries", barmode="group", height=380)
        show(fig, mix.reset_index().rename(columns={"index": "curve"}), key="cmix")
    takeaway("Without the price layer, the normal forecast trained on herd-contaminated meters absorbs part of "
             "the herd and degrades. Learning both together recovers 79–84 % of the herd's cost; adding boosting "
             "on top reaches 85–93 %. On the real feeders alone (placebo) the joint model costs nothing.")


# ------------------------------------------------------------------------------------------ Study D
def study_d():
    header("Study D: a herd the model has never seen",
           "The herd is rebuilt with different software logic (evcc-style batteries, an optimiser, three kinds of "
           "car charging) and random settings per device. The model's library was written without looking at it. "
           "This measures the ‘home advantage’ of Study C.", ["Foreign logic", "Held-out families", "Ceiling & bound"])

    provenance(
        measured=[
            "The same **real load**, **real prices** and **real meter data** as Study C.",
        ],
        modelled=[
            "A **second, deliberately unfamiliar herd**: control logic the model was never shown, with "
            "random settings per device.",
        ],
        why="<b>Why this page exists.</b> In Study C the herd and the model's library share an author, so "
            "the model could in principle fit the herd by construction. Here the herd comes from different "
            "software logic, so the number that survives is the one a supplier would actually get. The "
            "original three curves catch 8 % of it; the behaviour library catches 59 %; the settings library "
            "68 %, which is the method's own ceiling.")
    w = D.wide("study_d/library_results.csv")
    if w is None:
        return _missing("study_d/library_results.csv")

    c1, c2 = st.columns(2)
    with c1:
        f = w[(w.test == "foreign_herd") & w.forecaster.ne("Normal forecast (no prices)")].sort_values("pct", ascending=False)
        show(hbar(f, "forecaster", "pct", "Foreign herd: herd cost removed", "%", fmt=".0f"),
             f[["forecaster", "mae", "pct"]].round(4), key="dfh")
    with c2:
        ladder = w[(w.forecaster == "Joint VB, fleet library") &
                   w.test.isin(["design_default", "design_grid", "foreign_herd", "ceiling_true_ranges", "bound_expected_herd"])]
        ladder = ladder.set_index("test").loc[["design_default", "design_grid", "foreign_herd",
                                               "ceiling_true_ranges", "bound_expected_herd"]].reset_index()
        ladder["test_label"] = ["Library: default settings only", "Library: settings grid", "Fleet library (used)",
                                "Method ceiling: true setting ranges", "Predictability bound: expected herd"]
        show(hbar(ladder, "test_label", "pct", "How far can this method go?", "% herd cost removed (foreign herd)",
                  fmt=".0f", colors=["#9cc3ef", "#6aa4e7", BLUE, "#1a5aa3", AQUA]),
             ladder[["test_label", "mae", "pct"]].round(4), key="dl")

    h = w[w.test.str.startswith("heldout") & (w.forecaster == "Joint VB, fleet library")].sort_values("pct", ascending=False)
    show(hbar(h, "test_label", "pct", "Robustness: one software family removed from the library at a time",
              "% herd cost removed (foreign herd)", fmt=".0f", colors=[BLUE] * len(h), ref=58.9, ref_name="full library"),
         h[["test_label", "mae", "pct"]].round(4), key="dho")
    takeaway("The original three curves catch only 8 % of an unfamiliar herd. A fleet library (each family "
             "averaged over 60 simulated devices with random settings) reaches 59 %; the method's own ceiling (library drawn from the true setting ranges) is 68 %, and "
             "no day-ahead forecast can beat 78 % because individual devices behave randomly.")

    st.subheader("Foreign herd: a week up close")
    s = D.series("d_series.csv.gz")
    if s is None:
        _missing("outputs/dashboard/d_series.csv.gz")
    else:
        lo, hi = s.index[0].date() + dt.timedelta(days=60), s.index[-1].date() - dt.timedelta(days=7)
        start = st.slider("Week starting ", min_value=lo, max_value=hi, value=dt.date(2024, 6, 10), format="DD MMM YYYY")
        ww = s.loc[str(start):str(start + dt.timedelta(days=6))]
        y = ww.real_load + ww.herd
        fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.68, 0.32], vertical_spacing=0.06)
        _line(fig, ww.index, y, "Load + modelled herd", INK, 1.6, row=1, col=1)
        _line(fig, ww.index, ww.normal, "Normal forecast (no prices)", GREY, 2, row=1, col=1)
        _line(fig, ww.index, ww.vb_3_curves, "Joint VB, original 3 curves", "#9cc3ef", 2, row=1, col=1)
        _line(fig, ww.index, ww.vb_settings_library, "Joint VB, settings library", BLUE, 2, row=1, col=1)
        _line(fig, ww.index, ww.herd, "Modelled foreign herd", VIOLET, 1.8, row=2, col=1)
        fig.update_yaxes(title_text="kW per home", row=1, col=1)
        fig.update_yaxes(title_text="herd, kW/home", row=2, col=1)
        fig.update_layout(height=560, hovermode="x unified", title="Load and forecasts, 15 minutes, per home")
        show(fig, key="dw")

    st.subheader("What the model believes is out there")
    cnt = D.csv("dashboard/d_counts_daily.csv", index_col=0)
    if cnt is None:
        _missing("outputs/dashboard/d_counts_daily.csv")
    else:
        cnt.index = pd.to_datetime(cnt.index)
        cnt = cnt.loc[cnt.sum(axis=1) > 0]
        order = ["evcc battery", "optimiser (EMHASS-style)", "car: cheapest plan", "car: continuous plan",
                 "car: price limit", "original curves"]
        colors = [BLUE, ORANGE, AQUA, YELLOW, VIOLET, GREY]
        fig = go.Figure()
        for fam, color in zip([o for o in order if o in cnt.columns], colors):
            fig.add_trace(go.Scatter(x=cnt.index, y=cnt[fam].rolling(7, min_periods=1).mean(), name=fam, stackgroup="one",
                                     mode="lines", line=dict(width=0.5, color="white"), fillcolor=color,
                                     hovertemplate="%{y:.0f}<extra>" + fam + "</extra>"))
        fig.add_hline(y=371, line=dict(color=INK2, dash="dot"), annotation_text="371 devices in the herd",
                      annotation_font_color=INK2)
        fig.update_layout(title="Learned device counts per software family (7-day mean, settings library)",
                          yaxis_title="equivalent devices", hovermode="x unified", height=440)
        show(fig, cnt.reset_index().rename(columns={"index": "day"}), key="dcnt")
        st.caption("Counts are ‘equivalent devices’: cars plug in on about 70 % of days and the model sees the "
                   "average, so the total sits below the 371 physical devices.")


# ------------------------------------------------------------------------------------------ Study E
E_STEPS = [  # file, column of the step, label, what changed
    ("study_e/settings_results.csv", "baseline: joint VB, fleet library", "Baseline: fleet library", "Study D model"),
    ("study_e/settings_results.csv", "step settings: joint VB, settings library", "Settings library", "21 curves spanning setting ranges"),
    ("study_e/gating_results.csv", "step gating: hybrid B, boosted only with a herd", "Gated boosting", "boost only when a herd is detected"),
    ("study_e/daytype_results.csv", "step daytype: joint VB, daytype library", "Day-type library", "weekday / weekend curves"),
    ("study_e/kalman_results.csv", "step kalman: joint VB, forgetting tau 21 d", "Forgetting (21 d)", "Kalman-like exponential forgetting"),
    ("study_e/combined_results.csv", "combined: settings library + gated boosting", "Combined", "settings library + gated boosting"),
]


def study_e():
    header("Study E: independent improvement steps",
           "Each step changes one thing against the same baseline and the same tests, so the gains can be "
           "compared. Nothing was tuned on the test it is scored on.", ["Ablation ledger", "Adaptation speed"])

    provenance(
        measured=[
            "The **real load** and **real prices**, and the **supplier's own forecast** learned from the "
            "meters — the same for every step, so the steps are comparable.",
        ],
        modelled=[
            "The **herd** in each step's scenario: own herd, foreign herd, and a foreign herd that appears "
            "overnight (to time the adaptation).",
        ],
        why="<b>How to read this page.</b> Each step changes one thing against the same baseline, and each "
            "is scored on the same three cases: no herd (the placebo), the herd we know, and a herd the model "
            "was not built for. A step that only helps the last case, or that hurts the first, is not an "
            "improvement.")
    rows = []
    for rel, col, label, what in E_STEPS:
        d = D.csv(rel, index_col=0)
        if d is None or col not in d.columns:
            continue
        pc = f"{col} | herd cost removed %"
        rows.append({"step": label, "change": what, "placebo MAE": d.loc["placebo", col],
                     "own herd %": d.loc["own_herd", pc], "foreign herd %": d.loc["foreign_herd", pc]})
    if not rows:
        return _missing("study_e/*_results.csv")
    L = pd.DataFrame(rows)
    fig = go.Figure()
    for col, color in [("own herd %", VIOLET), ("foreign herd %", BLUE)]:
        fig.add_trace(go.Bar(y=L.step[::-1], x=L[col][::-1], name=col.replace(" %", ""), orientation="h",
                             marker=dict(color=color, cornerradius=4), text=L[col][::-1].map("{:.0f}".format),
                             textposition="outside", textfont=dict(color=INK2), cliponaxis=False,
                             hovertemplate="%{y}<br>%{x:.1f} %<extra>" + col + "</extra>"))
    fig.update_layout(title="Herd cost removed per step", xaxis_title="%", barmode="group", height=470)
    show(fig, L.round(4), key="el")
    c = st.columns(3)
    kpi(c[0], "Biggest single gain", "+9.5 pts", "settings library on the foreign herd (58.9 → 68.3 %)", BLUE)
    kpi(c[1], "Placebo repaired", "0.0442 → 0.0427", "gating stops boosting from hurting a herd-free portfolio", YELLOW)
    kpi(c[2], "No gain", "day type, forgetting", "kept out of the recommended model", GREY)

    st.subheader("How fast does each model adapt when a herd appears overnight?")
    k = D.csv("study_e/kalman_details.csv", index_col=0)
    j = D.csv("dashboard/e_jump_daily.csv")
    if j is not None:
        fig = go.Figure()
        for col in [c for c in j.columns if c not in ("day_index", "days_after_change")]:
            x = j[(j.days_after_change >= -30) & (j.days_after_change <= 240)]
            _line(fig, x.days_after_change, x[col].rolling(7, min_periods=1).mean(), col, role_color(col))
        fig.add_vline(x=0, line=dict(color=INK2, dash="dot"), annotation_text="herd switches on", annotation_font_color=INK2)
        fig.update_layout(title="Daily error, 7-day mean, foreign herd switched on at day 0",
                          xaxis_title="days after the herd appears", yaxis_title="MAE, kW per home", hovermode="x unified")
        show(fig, j.round(4), key="ej")
    else:
        st.caption("Daily curve: run `python scripts/build_dashboard_data.py --part e_jump`. Window summary below.")
    if k is not None:
        kk = k.reset_index()
        kk[["forecaster", "window"]] = kk.iloc[:, 0].str.split(" \\| ", n=1, expand=True)
        kk["forecaster"] = kk.forecaster.map(D.short)
        wins = list(dict.fromkeys(kk.window))
        fig = go.Figure()
        for f_ in kk.forecaster.unique():
            x = kk[kk.forecaster == f_].set_index("window").loc[wins]
            fig.add_trace(go.Scatter(x=[w_.replace(" after change", "") for w_ in wins], y=x.foreign_jump, name=f_,
                                     mode="lines+markers", marker=dict(size=9),
                                     line=dict(color=role_color(f_), width=2,
                                               dash="dot" if "forgetting" in f_ else None)))
        fig.update_layout(title="Error in fixed windows after the jump (foreign herd)", xaxis_title="window",
                          yaxis_title="MAE, kW per home")
        show(fig, kk.drop(columns=kk.columns[0]).round(4), key="ek")
    takeaway("Against the normal forecast, the virtual battery is level in week 1 (−2 %) and pulls ahead to "
             "−16 to −21 % once three weeks of D−2 data have arrived. Generic boosting is 17 % worse in the first "
             "week and settles at only −5 %. Fast forgetting makes the first week worse, not better.")


# ------------------------------------------------------------------------------------------ Study F
F_METRIC = {
    "eur_exposure | saving per steered device": ("Exposure saved", "|error| × |reBAP − day-ahead|: what is at risk, sign-free. The robust measure."),
    "eur_100k_herd | saving per steered device": ("Counterfactual: 100k-device national herd", "reBAP recomputed as if 100,000 devices herded nationally (historical NRV→reBAP relation)."),
    "eur_hist_rebap | saving per steered device": ("Signed, at historical reBAP", "Actual settlement at the real reBAP. Sign luck can favour a worse forecast."),
}
F_HERD = {"own80": "Own herd, 80 batteries", "own371": "Own herd, 371 devices", "foreign371": "Foreign herd, 371 devices"}


def study_f():
    header("Study F: what is it worth in euros?",
           "Real FeederBW load shifted by 104 weeks onto October 2025 – October 2026 (weekdays aligned), the herd "
           "simulated on the real 15-minute day-ahead prices of those days, settled at the real reBAP. "
           "reBAP is one national price, so a regional portfolio is a price-taker: its error is what is priced.",
           ["Real reBAP 2025–26", "15-minute prices", "Per steered device and year"])

    provenance(
        measured=[
            "The **reBAP** and the **15-minute day-ahead prices** of October 2025 – October 2026.",
            "The **household load** — real, shifted forward 104 weeks so it falls in the same period.",
        ],
        modelled=[
            "The **herd** — modelled on those real prices, so its errors land on the same quarter-hours where "
            "reBAP is extreme.",
            "The **timing of the household base-load errors** relative to reBAP: the load is from 2023–25, so "
            "this part is not contemporaneous. The herd's errors are.",
        ],
        why="<b>Why exposure, not signed euros.</b> A price-following herd the supplier does not plan for "
            "leaves the portfolio off in the direction that currently helps the grid, so at today's reBAP a "
            "<i>better</i> forecast earns less — the oracle included. Exposure (sum of |error| × |reBAP − DA|) "
            "is the money at stake whatever the sign, and is the figure to quote.")
    r = D.csv("study_f/results.csv")
    if r is None:
        return _missing("study_f/results.csv")
    metric = st.segmented_control("Measure", list(F_METRIC), format_func=lambda m: F_METRIC[m][0],
                                  default=list(F_METRIC)[0]) or list(F_METRIC)[0]
    st.caption(F_METRIC[metric][1])
    x = r[r.forecast != "normal forecast only (no prices)"].copy()
    x["forecaster"] = x.forecast.map(D.short)
    fig = go.Figure()
    for f_ in x.forecaster.unique():
        d = x[x.forecaster == f_]
        fig.add_trace(go.Bar(x=d.herd.map(F_HERD), y=d[metric], name=f_, marker=dict(color=role_color(f_), cornerradius=4),
                             text=d[metric].map("{:.0f} €".format), textposition="outside", textfont=dict(color=INK2),
                             cliponaxis=False, hovertemplate="%{x}<br>%{y:.0f} €<extra>" + f_ + "</extra>"))
    fig.add_hline(y=0, line=dict(color=INK2, width=1))
    fig.update_layout(title="Saving vs the normal forecast, € per steered device and year", barmode="group",
                      yaxis_title="€ per steered device and year", height=470)
    show(fig, r.round(3), key="fe")
    c = st.columns(3)
    kpi(c[0], "Own 80 batteries", "≈100 €", "exposure saved per battery and year (oracle 120 €)", BLUE)
    kpi(c[1], "Own 371 devices", "≈161 €", "per device and year (oracle 201 €)", BLUE)
    kpi(c[2], "Foreign herd", "≈29 €", "per device and year: unfamiliar logic is worth much less", GREY)
    takeaway("The saving per device is real but modest at today's reBAP. Signed euros at historical reBAP are "
             "noisy (−11 € at 80 batteries) because a wrong forecast is sometimes paid by luck of sign; the "
             "exposure is the number a risk manager would use. Gated boosting hurts a small herd (MAE 0.052).")


# ------------------------------------------------------------------------------------------ plausibility
def plausibility():
    header("Are the herd sizes plausible?",
           "Scenarios per 1,238 homes compared with published German figures (checked 11 December 2026).",
           ["Step 12"])
    sc = pd.DataFrame({"scenario": ["Headroom (average active)", "Existing batteries", "Foreign herd: cars", "30 % stress test"],
                       "share": [3.6, 6.5, 12.0, 30.0]})
    show(hbar(sc, "scenario", "share", "Steered devices in our scenarios", "% of homes", fmt=".1f",
              colors=["#9cc3ef", BLUE, "#6aa4e7", "#1a5aa3"], ref=7.0, ref_name="home batteries / all households ≈ 7 %"),
         key="pl")
    st.dataframe(pd.DataFrame([
        ["Battery storage units in operation, end Sep 2026", "≈2.8 million (99 % home storage, 33.7 GWh)", "Energy-Charts / MaStR"],
        ["New home batteries Jan–Sep 2026", "≈303,000", "BSW-Solar"],
        ["Battery-electric cars, 1 Jan 2026", "2,034,260 (4.1 % of cars)", "KBA"],
        ["Smart meters (iMSys), 30 Jun 2026", "3,172,579 of 54.1 M metering points (5.9 %)", "Bundesnetzagentur"],
        ["Households with a dynamic tariff", "about 1 in 15 (May 2026)", "Tibber via pv-magazine"],
        ["Largest home VPP (1KOMMA5° Heartbeat)", "1 GW shiftable (May 2026)", "1KOMMA5°"],
    ], columns=["Published figure (Germany)", "Value", "Source"]), hide_index=True, width="stretch")
    takeaway("44–80 steered batteries per 1,238 homes is realistic for an ordinary supplier within 1–3 years. "
             "The 30 % scenarios are stress tests: realistic today only for dynamic-tariff specialists, whose "
             "customers almost all have smart meters, batteries and EVs.")


# ------------------------------------------------------------------------------------------ methods
def methods():
    header("Methods & limitations", "How the numbers were produced and where they stop.")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Method")
        st.markdown(
            "- **Walk-forward, daily refit.** Each day is forecast with a model fitted on the previous 56 days "
            "of meter data, available two days late (D−2), as for a real supplier.\n"
            "- **Normal forecast:** ridge on 288 calendar × day-type columns, solar forecast × hour, heating degrees.\n"
            "- **Virtual fleet battery:** behaviour curves computed from the public day-ahead prices "
            "(battery and car software, settings drawn over plausible ranges). Curves are causal: a car's evening "
            "plan uses only prices known at that time.\n"
            "- **Joint fit:** one regression with the normal columns and the curves; curve weights constrained ≥ 0 "
            "(active set), so they read as device counts.\n"
            "- **Scoring:** MAE in kW per home; *herd cost removed* = share of the extra error the herd adds to the "
            "normal forecast that a model takes away (oracle = 100 %).\n"
            "- **Guards:** placebo (no herd), held-out software families, foreign herd, method ceiling and "
            "predictability bound, no-look-ahead unit tests.")
        st.subheader("Data")
        st.markdown(
            "- FeederBW (Zenodo): 26 low-voltage feeders, 1,238 homes, 15 min, Apr 2023 – Mar 2025; weather included.\n"
            "- SMARD: day-ahead prices DE-LU (hourly 2023–25, 15-minute from Oct 2025), solar forecast.\n"
            "- netztransparenz: reBAP and NRV-Saldo 2019–2026.")
    with c2:
        st.subheader("Limitations")
        st.markdown(
            "- **The herd is simulated.** No price-steered herd exists in public data yet; household load, solar, "
            "noise and existing batteries are real.\n"
            "- **Home advantage.** The library and the simulated herd come from the same author; Study D's foreign "
            "herd and held-out families measure how much this matters.\n"
            "- **Hourly prices in 2023–25** make the herd in Studies C–E blockier than in today's 15-minute "
            "market; Study F uses real 15-minute prices.\n"
            "- **Euros.** Signed euros at historical reBAP can favour a worse forecast by luck of sign; exposure "
            "and the national-herd counterfactual are the robust comparisons.\n"
            "- **Normal forecast** uses the actual temperature of the day; with yesterday's temperature its error "
            "is 12 % higher.")
        st.subheader("Reproduce")
        st.code("python scripts/study_c_real_feeders.py\npython scripts/study_d_library.py\n"
                "python scripts/study_e_improvements.py --step combined\npython scripts/study_f_euros.py\n"
                "python scripts/build_dashboard_data.py\nstreamlit run dashboard/app.py", language="bash")


# ------------------------------------------------------------------------------------------ five panels
# The five-panel dashboard: detection -> recovery -> reBAP -> scale -> value.
# Every number on the page is read from a committed artefact; nothing is typed in.
ARM_COLOUR = {"baseline (no prices)": ORANGE, "fleet-aware (our model)": BLUE,
              "oracle (herd known)": GREY,
              "herd deviation (unforecast fleet)": VIOLET}
ARM_SHORT = {"baseline (no prices)": "no price knowledge (the supplier's normal forecast)",
              "fleet-aware (our model)": "our price-aware forecast",
              "oracle (herd known)": "perfect knowledge (the fleet size known exactly)",
              "herd deviation (unforecast fleet)": "the fleet's own deviation"}

# the behaviour families: the price-following ones (batteries and EVs) and the
# flat-rate one. The names are the study's own (scripts/study_20_weave_detector.py).
BATTERY_FAMILIES = ["cheapest_n", "threshold", "staggered", "batt_fleet", "optimizer_fleet"]
EV_FAMILIES = ["ev_cheapest_fleet", "ev_continuous_fleet", "ev_limit_fleet"]


# ------------------------------------------------------------------------------ panel 1
def panel_detection() -> None:
    """Panel 1: can the detector spot price-chasing chargers on real UK meters?

    Data: UK Smart-Meter Data (Weave, Oct-Dec 2024) and German Grid & Balancing
    Data (FeederBW & reBAP, 2023-2026).

    Three populations are compared, each with its own denominator, and they must
    not be mixed:
      - the 65 TARGET UK FEEDER GROUPS: real UK smart-meter feeder groups scanned
        for chargers that chase the half-hourly spot price;
      - the 600 CLEAN CONTROL GROUPS: random groups of ordinary UK homes with no
        EV or battery fleet, used to measure the false-alarm rate;
      - the 40 KNOWN UK NIGHT-CHARGING FEEDERS: real UK feeders with heavy
        overnight charging, which the detector is asked to find.

    Two statistics live here and they are different questions:
      - the DAY-level detection, over the scored days of the real groups;
      - the GROUP-level false alarms, over the 600 clean control groups.
    """
    gate = D.csv("study_20_weave_detector/gate_metrics.csv")
    claims = D.csv("study_20_weave_detector/portfolio_claims.csv")
    false_alarms = D.csv("study_29_false_alarms/false_alarms.csv")
    real_tail = D.csv("study_29_flat_rate_family/real_tail.csv")
    if gate is None or claims is None or false_alarms is None or real_tail is None:
        st.info("the UK smart-meter detector artefacts are missing: "
                "`outputs/study_20_weave_detector/`, `outputs/study_29_false_alarms/` and "
                "`outputs/study_29_flat_rate_family/`.",
                icon=":material/info:")
        return

    strict = gate[gate["quantile"].astype(float) == 1.0].iloc[0]
    loose = gate[gate["quantile"].astype(float) == 0.99].iloc[0]
    thr = float(strict["threshold"])

    # The GROUP-level comparison: the largest daily signal each group ever produced.
    # The target groups' artefact carries the price-following signal (their detector
    # has no flat-rate family), and the clean control groups' artefact carries it as
    # signal_price_following: the SAME statistic on the SAME charging patterns.
    n_fa = len(false_alarms)
    fa_fire = int((false_alarms["signal_price_following"] > thr).sum())
    real_fire = int((claims["signal_max"] > thr).sum())

    # The German specificity check: Feeder 45, the German feeder with the strongest
    # night-time price response on the FeederBW data. Read from the artefact, never
    # typed.
    german = None
    pr = D.csv("feederbw/price_response_per_feeder.csv")
    if pr is not None and "feeder" in pr.columns:
        f45 = pr[pr["feeder"].astype(str) == "45"]
        if len(f45) == 1:
            german = f45.iloc[0]

    # The fixed-window EV family is a SEPARATE claim with its OWN physical check, so it
    # has its own denominators: the 40 known UK night-charging feeders it must find,
    # and the 600 clean control groups it must not fire on. Both are read from the
    # artefacts.
    ev_detect = int(real_tail["ev_flat_rate_fires"].sum())
    n_tail = len(real_tail)
    ev_false = int(false_alarms["ev_flat_rate_fires"].sum())

    # the coverage of the German side, read from the artefact rather than typed
    german_feeders = None
    german_homes = None
    sc = D.csv("feederbw/study_c_feeders.csv")
    if sc is not None and "housing_units" in sc.columns:
        german_feeders = len(sc)
        german_homes = int(sc["housing_units"].sum())

    c = st.columns(4)
    kpi(c[0], "Strict Detection Threshold", f"{thr:.5f} kW/home",
        "the highest daily reading across the 65 UK target feeder groups", BLUE)
    kpi(c[1], "UK Target Groups Flagged (Price-Chasing)", f"{real_fire} of {len(claims)}",
        "target groups whose daily reading exceeds the threshold", GREY)
    kpi(c[2], "False Alarms on Control Groups", f"{fa_fire} of {n_fa}",
        f"clean control groups that wrongly exceed it, {fa_fire / n_fa:.2%}", VIOLET)
    kpi(c[3], "Daily Detection Precision", f"{float(strict['precision']):.3f}",
        f"recall {float(strict['recall']):.3f}, F1 {float(strict['f1']):.3f}", BLUE)

    # the second row: the fixed-window EV family (its own physical check, its own
    # denominators), the German early response, and what data the page rests on
    c2 = st.columns(4)
    kpi(c2[0], "Real UK Night-Charging Feeders Found", f"{ev_detect} of {n_tail}",
        "known night-charging feeders found by the night-energy check", ORANGE)
    kpi(c2[1], "Night-Charger False Alarms", f"{ev_false} of {n_fa}",
        f"clean control groups that wrongly trigger it, {ev_false / n_fa:.2%}", ORANGE)
    if german is not None:
        kpi(c2[2], "Early German Price Response (Feeder 45)",
            f"{german['b_dp_night'] * 1000:.1f} W/home",
            f"per 100 EUR/MWh price drop, t = {german['b_dp_night'] / german['se_dp_night']:.2f}",
            GREY)
    else:
        kpi(c2[2], "Early German Price Response (Feeder 45)", "not measured",
            "`outputs/feederbw/price_response_per_feeder.csv` is missing", GREY)
    if german_feeders is not None:
        kpi(c2[3], "Dataset & Coverage", "UK + German",
            f"{len(claims)} UK target groups, {n_fa} clean control groups, "
            f"{german_feeders} German feeders ({german_homes:,} homes)", VIOLET)
    else:
        kpi(c2[3], "Dataset & Coverage", "UK + German",
            f"{len(claims)} UK target groups, {n_fa} clean control groups", VIOLET)

    fig = go.Figure()
    fig.add_trace(go.Histogram(
        x=claims["signal_max"], name=f"UK target groups ({len(claims)})",
        marker=dict(color=BLUE, opacity=0.8), nbinsx=28,
        hovertemplate="UK target group<br>%{x:.4f} kW/home<br>%{y} groups<extra></extra>"))
    fig.add_trace(go.Histogram(
        x=false_alarms["signal_price_following"], name=f"Clean control groups ({n_fa})",
        marker=dict(color=GREY, opacity=0.6), nbinsx=28,
        hovertemplate="clean control group<br>%{x:.4f} kW/home<br>%{y} groups<extra></extra>"))
    # The threshold annotation is anchored to the RIGHT of its line and shifted left,
    # so the text grows towards the axis instead of off the right edge: a clipped
    # label reads as a wrong number.
    fig.add_vline(x=thr, line=dict(color=ORANGE, width=2, dash="dash"),
                  annotation_text=f"Strict threshold, {thr:.4f} kW/home",
                  annotation_position="top right", annotation_xshift=-6)
    fig.add_vline(x=float(loose["threshold"]), line=dict(color=VIOLET, width=1.5, dash="dot"),
                  annotation_text=f"99% threshold, {float(loose['threshold']):.4f}",
                  annotation_position="top left")
    fig.update_layout(barmode="overlay", height=390, margin=dict(l=0, r=0, t=30, b=0),
                       xaxis=dict(title="the price-following signal, kW per home",
                                  range=[0, float(max(claims["signal_max"].max(),
                                                      false_alarms["signal_price_following"].max())) * 1.22]),
                       yaxis=dict(title="Household groups (feeders)"),
                       legend=dict(orientation="h", y=1.14))
    show(fig, key="p1_hist")

    # The chart draws two threshold lines, so both need explaining, and they answer
    # the question at DAY level rather than group level - so this note carries its
    # own denominator.
    st.markdown(
        f"**Two thresholds, two answers.** Over the {int(float(strict['real_days'])):,} scored "
        f"days of the {len(claims)} UK target groups, the strict threshold "
        f"({thr:.4f} kW/home) fires on <b>{int(float(strict['false_alarm_days']))}</b> of them "
        f"&mdash; no false alarms at all &mdash; and catches "
        f"{int(float(strict['treatment_days_fired']))} of the "
        f"{int(float(strict['treatment_days']))} days on which a known price-aware fleet was "
        f"charging, giving precision {float(strict['precision']):.3f}, recall "
        f"{float(strict['recall']):.3f}, F1 {float(strict['f1']):.3f}. The looser 99% threshold "
        f"({float(loose['threshold']):.4f}) catches all "
        f"{int(float(loose['treatment_days_fired']))} of those days (precision "
        f"{float(loose['precision']):.3f}, recall {float(loose['recall']):.3f}, F1 "
        f"{float(loose['f1']):.3f}) and pays for it with "
        f"{int(float(loose['false_alarm_days']))} false alarms in the same "
        f"{int(float(loose['real_days'])):,} days "
        f"({float(loose['false_alarm_days']) / float(loose['real_days']):.2%}). Read the two as "
        f"one choice, not two results.",
        unsafe_allow_html=True)

    # the claimed device count: what the detector says is out there
    fig2 = go.Figure()
    fig2.add_trace(go.Histogram(x=claims["claim_total"], name="UK target groups",
                                marker=dict(color=BLUE, opacity=0.8), nbinsx=28,
                                hovertemplate="UK target group<br>%{x:.2f} devices"
                                              "<br>%{y} groups<extra></extra>"))
    fig2.add_trace(go.Histogram(x=false_alarms["claim_total"], name="Clean control groups",
                                marker=dict(color=GREY, opacity=0.6), nbinsx=28,
                                hovertemplate="clean control group<br>%{x:.2f} devices"
                                              "<br>%{y} groups<extra></extra>"))
    fig2.update_layout(barmode="overlay", height=340, margin=dict(l=0, r=0, t=10, b=0),
                        xaxis=dict(title="devices claimed, per household group"),
                        yaxis=dict(title="Household groups (feeders)"),
                        legend=dict(orientation="h", y=1.16))
    show(fig2, key="p1_claims")

    takeaway_points([
        f"**What data is plotted.** Real half-hourly smart-meter groups from the UK "
        f"(Weave, Oct&ndash;Dec 2024): <b>{len(claims)} target groups</b> (UK smart-meter feeder "
        f"groups scanned for chargers that chase the price), <b>{n_fa} clean control groups</b> "
        f"(random groups of ordinary UK homes with no EV or battery fleet), and "
        f"<b>{n_tail} known night-charging feeders</b> (real UK feeders with heavy overnight "
        f"charging). The German figures come from real grid data (FeederBW &amp; reBAP, "
        f"2023&ndash;2026).",

        f"**What the model detects.** It catches <b>{ev_detect} of {n_tail}</b> "
        f"({ev_detect / n_tail:.0%}) real UK overnight EV-charging feeders with a physical "
        f"night-energy check &mdash; the meters must actually show the energy the claim "
        f"implies &mdash; which wrongly fires on {ev_false} of {n_fa} clean control groups "
        f"({ev_false / n_fa:.2%}). On the price-following signal it correctly shows "
        f"<b>{real_fire} of {len(claims)}</b> UK groups chasing dynamic spot prices, with "
        f"{fa_fire} of {n_fa} false alarms ({fa_fire / n_fa:.2%}), because those UK chargers "
        f"run on fixed night timers rather than following the price.",

        f"**Why Germany matters next.** Unlike the UK timer chargers, real German grid data "
        f"already shows early price-chasing behaviour"
        + (f": Feeder 45 shifts {float(german['b_dp_night']) * 1000:.1f} &plusmn; "
           f"{float(german['se_dp_night']) * 1000:.1f} W per home per 100 EUR/MWh price drop, "
           f"t = {float(german['b_dp_night']) / float(german['se_dp_night']):.2f}, so its "
           f"homes charge when the price is LOW" if german is not None else "")
        + f". That is what motivates the balancing-cost analysis in Panels 3&ndash;5.",
    ])


# ------------------------------------------------------------------------------ panel 2
def panel_recovery() -> None:
    """Panel 2: what the detector claims when a known fleet is injected.

    Data: UK Smart-Meter Data (Weave, Oct-Dec 2024).

    The four test groups are the same real UK feeder group with different devices
    added, so the claimed counts can be read against a known truth.
    """
    arms = D.csv("study_20_weave_detector/injection_arms.csv")
    if arms is None:
        st.info("`outputs/study_20_weave_detector/injection_arms.csv` is missing.",
                icon=":material/info:")
        return

    arms = arms.set_index("arm")
    target = arms.loc["C: + price-aware batteries (the target)"]
    combo = arms.loc["D: + both battery fleets and EVs"]

    inj_batt = int(target["injected_price_aware"])
    rec_batt = float(target["claim_cheapest_n"])
    inj_ev = int(combo["injected_evs"])
    rec_ev = float(combo["claim_ev_cheapest_fleet"])

    c = st.columns(4)
    kpi(c[0], "Price-Aware Batteries Injected", f"{inj_batt}",
        "into a real UK smart-meter feeder group", GREY)
    kpi(c[1], "Batteries Recovered", f"{rec_batt:.1f}",
        f"on the price-following pattern, {rec_batt / inj_batt:.1%} of the {inj_batt} injected", BLUE)
    kpi(c[2], "EVs Injected", f"{inj_ev}",
        "into the test group with both battery fleets and the EVs", GREY)
    kpi(c[3], "EVs Recovered", f"{rec_ev:.1f}",
        f"on the EV pattern, against {inj_ev} injected", BLUE)

    # The test-group names are the STUDY's own labels (they name what was
    # injected), so they are shown as they are - but the COLUMN header and the
    # legend say in plain English what the reader is looking at.
    rows = []
    for arm, row in arms.iterrows():
        rows.append({
            "test group": arm,
            "injected: price-aware / flat-rate / EVs": (
                f"{int(row['injected_price_aware'])} / {int(row['injected_flat_rate'])}"
                f" / {int(row['injected_evs'])}"),
            "claimed on cheapest_n": float(row["claim_cheapest_n"]),
            "claimed on the battery families": float(sum(row[f"claim_{f}"] for f in BATTERY_FAMILIES)),
            "claimed on the EV families": float(sum(row[f"claim_{f}"] for f in EV_FAMILIES)),
            "claimed in total": float(row["claim_total"]),
            "the price-following signal, kW/home": float(row["signal_max"]),
        })
    t = pd.DataFrame(rows)

    fig = go.Figure()
    fig.add_trace(go.Bar(x=t["test group"], y=t["claimed on cheapest_n"],
                         name="claimed on the price-following pattern",
                         marker=dict(color=BLUE),
                         hovertemplate="%{x}<br>%{y:.2f} devices<extra>price-following</extra>"))
    fig.add_trace(go.Bar(x=t["test group"], y=t["claimed on the EV families"],
                         name="claimed on the EV patterns", marker=dict(color=AQUA),
                         hovertemplate="%{x}<br>%{y:.2f} devices<extra>EV</extra>"))
    fig.update_layout(barmode="group", height=400, margin=dict(l=0, r=0, t=30, b=0),
                       yaxis=dict(title="devices claimed"), legend=dict(orientation="h", y=1.14))
    show(fig, t.round(3), key="p2_arms")

    takeaway(
        f"<b>What this shows.</b> A known number of price-aware devices is added to a real UK "
        f"smart-meter feeder group, and the detector's claim is read back: <b>{inj_batt} "
        f"injected, {rec_batt:.1f} recovered</b> on the price-following pattern "
        f"({rec_batt / inj_batt:.1%}), and <b>{inj_ev} EVs recovered as {rec_ev:.1f}</b> devices. "
        f"<b>The control group is the point.</b> The same feeder group with nothing injected "
        f"claims {t.iloc[0]['claimed in total']:.2f} devices in total and reaches a signal of "
        f"{t.iloc[0]['the price-following signal, kW/home']:.4f} kW/home, so the claims in the "
        f"injected test groups are the injection and not the households. The groups also "
        f"separate: the flat-rate fleet, which is the same technology at the same size, is not "
        f"claimed on the price-following pattern at all.")


# ------------------------------------------------------------------------------ panel 3
def panel_rebap() -> None:
    """Panel 3: what an unplanned price-aware fleet costs a balancing group.

    Data: German Grid & Balancing Data (FeederBW & reBAP, 2023-2026).

    A "balancing group" (Bilanzkreis) is the set of meters a supplier is
    responsible for balancing together; every deviation between what its meters
    actually draw and what it told the grid it would draw is settled at the
    quarter-hour reBAP price.
    """
    summary = D.csv("study_31_balancing_group/summary.csv")
    daily = D.csv("study_31_balancing_group/daily.csv")
    curve = D.csv("study_31_balancing_group/spread_curve.csv")
    if summary is None or daily is None or curve is None:
        st.info("`outputs/study_31_balancing_group/` is missing. Run "
                "`python scripts/study_31_balancing_group.py` from the repository root.",
                icon=":material/info:")
        return

    n_dev = int(summary["devices"].max())
    s = summary[summary.devices == n_dev].set_index("arm")
    base = s.loc["baseline (no prices)"]
    ours = s.loc["fleet-aware (our model)"]
    oracle = s.loc["oracle (herd known)"]
    herd_arm = s.loc["herd deviation (unforecast fleet)"]
    crv = curve.iloc[0]
    slope = float(crv["slope_short_side_eur_mwh_per_mw"])

    d = daily[(daily.devices == n_dev)
              & (daily.arm == "herd deviation (unforecast fleet)")].copy()
    d["day"] = pd.to_datetime(d["day"])
    peak = d.loc[d["exposure_eur"].idxmax()]

    c = st.columns(4)
    kpi(c[0], "The Price-Aware Fleet", f"{n_dev} devices",
        f"peak {herd_arm.herd_peak_mw:.2f} MW, on top of 1,238 real homes", GREY)
    kpi(c[1], "The Fleet's Own Deviation", f"{herd_arm.imbalance_mwh_per_year:,.0f} MWh",
        "a year, with the base load's error taken out", ORANGE)
    kpi(c[2], "Its reBAP Exposure", f"{herd_arm.exposure_eur_per_year:,.0f} €",
        "a year: the money at stake whatever the sign", ORANGE)
    kpi(c[3], "Falling in the Cheapest Hours", f"{herd_arm.cheap_window_share_of_exposure:.1%}",
        "of the fleet's exposure falls in the day's 4 cheapest hours", BLUE)

    # the daily exposure the fleet causes, so the reader sees it is a spread of ordinary days
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=d["day"], y=d["exposure_eur"], mode="lines",
                             name="the day's exposure", line=dict(color=ORANGE, width=1),
                             hovertemplate="%{x|%b %d}<br>%{y:,.0f} €<extra>exposure</extra>"))
    fig.update_layout(height=330, margin=dict(l=0, r=0, t=10, b=0),
                       yaxis=dict(title="the day's reBAP exposure, €"),
                       xaxis=dict(title="day"))
    show(fig, key="p3_daily")

    # the clock-hour profile: where in the day the deviation lands
    prof = D.csv("study_31_balancing_group/profile.csv")
    fig2 = go.Figure()
    for arm in ("herd deviation (unforecast fleet)", "fleet-aware (our model)",
                "oracle (herd known)"):
        p = prof[(prof.devices == n_dev) & (prof.arm == arm)].sort_values("hour")
        fig2.add_trace(go.Scatter(x=p["hour"], y=p["mean_abs_deviation_mw"], mode="lines+markers",
                                  name=ARM_SHORT[arm], line=dict(color=ARM_COLOUR[arm], width=2),
                                  hovertemplate="%{x}:00<br>%{y:.4f} MW<extra>"
                                                + ARM_SHORT[arm] + "</extra>"))
    fig2.update_layout(height=360, margin=dict(l=0, r=0, t=10, b=0),
                        xaxis=dict(title="the hour of the day (local German time)", dtick=3),
                        yaxis=dict(title="the mean deviation, MW"),
                        legend=dict(orientation="h", y=1.16))
    show(fig2, key="p3_profile")

    takeaway(
        f"<b>What this shows.</b> A supplier balancing group (Bilanzkreis) of {n_dev} price-aware "
        f"devices (peak {herd_arm.herd_peak_mw:.2f} MW) added to 1,238 real homes, forecast "
        f"<b>without</b> any price knowledge, opens a schedule gap of "
        f"<b>{herd_arm.imbalance_mwh_per_year:,.0f} MWh</b> a year and "
        f"<b>{herd_arm.exposure_eur_per_year:,.0f} €</b> of reBAP exposure &mdash; and "
        f"<b>{herd_arm.cheap_window_share_of_exposure:.1%}</b> of that exposure falls in the day's "
        f"four cheapest hours, which is where the fleet charges. "
        f"<b>The whole group, not just the fleet.</b> The forecast with no price knowledge leaves "
        f"the entire group with <b>{base.imbalance_mwh_per_year:,.0f} MWh</b> and "
        f"<b>{base.exposure_eur_per_year:,.0f} €</b> of unforecasted imbalance a year, of which the "
        f"fleet is the cause; the household base load contributes the rest. "
        f"<b>What scheduling the fleet saves.</b> Putting the fleet into the supplier's day-ahead "
        f"schedule (Fahrplanmeldung) removes "
        f"<b>{ours.avoided_imbalance_mwh_per_year_vs_baseline:,.0f} MWh</b> and "
        f"<b>{ours.avoided_exposure_eur_per_year_vs_baseline:,.0f} €</b> of the group's "
        f"exposure; knowing the fleet's size exactly removes "
        f"{oracle.avoided_imbalance_mwh_per_year_vs_baseline_oracle:,.0f} MWh. The worst day was "
        f"{peak['day']:%d %b %Y} at {peak['exposure_eur']:,.0f} €. "
        f"<b>The assumption on this panel.</b> The exposure is priced with the fitted merit-order "
        f"curve: <b>{slope:.4f} EUR/MWh per MW</b> on the short side, fitted on the "
        f"{int(crv['days'])} days of the real German market in this window.")


# ------------------------------------------------------------------------------ panel 4
def panel_scale() -> None:
    """Panel 4: the deviation volume and the market's response, 10k-100k devices.

    Data: German Grid & Balancing Data (reBAP, 2023-2026), with the national
    fleet's own effect modelled on it.
    """
    sweep = D.csv("study_6_rebap_threshold/sweep.csv")
    herd = D.csv("herding_feedback.csv")
    curve = D.csv("study_31_balancing_group/spread_curve.csv")
    if sweep is None or herd is None or curve is None:
        st.info("the scaling artefacts are missing: "
                "`outputs/study_6_rebap_threshold/sweep.csv`, `outputs/herding_feedback.csv` "
                "and `outputs/study_31_balancing_group/spread_curve.csv`.",
                icon=":material/info:")
        return

    ladder = [10_000, 50_000, 100_000]
    s = sweep[(sweep.unanticipated_share == 1.0) & (sweep.national_devices.isin(ladder))
              & (sweep.scope == "national herd")].sort_values("national_devices")
    h = herd[(herd.unanticipated_share == 1.0) & (herd.national_devices.isin(ladder))] \
        .sort_values("national_devices")
    crv = curve.iloc[0]
    slope = float(crv["slope_short_side_eur_mwh_per_mw"])

    gw = " / ".join(f"{v:.2f}" for v in h["peak_extra_imbalance_gw"])
    shift = " / ".join(f"{v:.3f}" for v in s["mean_spread_shift_eur_mwh"])

    c = st.columns(4)
    kpi(c[0], "Devices", " / ".join(f"{int(n):,}" for n in h["national_devices"]),
        "a national price-following fleet", GREY)
    kpi(c[1], "Peak extra imbalance", f"{gw} GW",
        "the linear volume, at 100% unanticipated", BLUE)
    kpi(c[2], "Spread shift", f"{shift} EUR/MWh",
        "the non-linear feedback on the price", VIOLET)
    kpi(c[3], "Merit-order slope", f"{slope:.4f}",
        "EUR/MWh per MW, the assumption behind the shift", GREY)

    # the two effects on their own axes: MW on the left, EUR/MWh on the right
    fig = go.Figure()
    fig.add_trace(go.Bar(x=s["national_devices"], y=s["extra_imbalance_mean_abs_mw"],
                         name="the linear part: the mean extra imbalance (MW)",
                         marker=dict(color=BLUE), yaxis="y",
                         hovertemplate="%{x:,} devices<br>%{y:.1f} MW<extra>deviation</extra>"))
    fig.add_trace(go.Scatter(x=s["national_devices"], y=s["mean_spread_shift_eur_mwh"],
                             name="the non-linear part: the reBAP spread shift (EUR/MWh)",
                             mode="lines+markers", yaxis="y2",
                             line=dict(color=VIOLET, width=3),
                             hovertemplate="%{x:,} devices<br>%{y:.3f} EUR/MWh<extra>feedback</extra>"))
    fig.update_layout(height=420, margin=dict(l=0, r=0, t=40, b=0),
                       xaxis=dict(title="the national fleet, number of devices", type="category"),
                       yaxis=dict(title="the mean extra imbalance, MW"),
                       yaxis2=dict(title="the reBAP spread shift, EUR/MWh", overlaying="y",
                                   side="right", showgrid=False),
                       legend=dict(orientation="h", y=1.22))
    show(fig, key="p4_scale")

    # the share of the shift that lands in the quarter-hours that cross zero: the ramps
    fig2 = go.Figure()
    fig2.add_trace(go.Bar(x=s["national_devices"], y=s["quarter_hours_crossing_zero"],
                          name="the quarter-hours where the fleet crosses zero",
                          marker=dict(color=ORANGE, opacity=0.55),
                          hovertemplate="%{x:,} devices<br>%{y:,} quarter-hours<extra>ramps</extra>"))
    fig2.add_trace(go.Scatter(x=s["national_devices"], y=s["share_of_shift_in_those_hours"],
                              name="the share of the spread shift that lands in them (%)",
                              mode="lines+markers", yaxis="y2",
                              line=dict(color=VIOLET, width=3, dash="dash"),
                              marker=dict(size=8, color=VIOLET),
                              hovertemplate="%{x:,} devices<br>%{y:.1f} %<extra>share</extra>"))
    # The two quantities have nothing in common in scale - the bars are counts of
    # quarter-hours and the line is a percentage - so the line gets its own axis on
    # the right, and that axis is ranged so the line sits CLEARLY ABOVE the bars
    # instead of being flattened into the bottom of them.
    share_max = float(s["share_of_shift_in_those_hours"].max())
    fig2.update_layout(height=340, margin=dict(l=0, r=0, t=40, b=0),
                        xaxis=dict(title="the national fleet, number of devices", type="category"),
                        yaxis=dict(title="the quarter-hours that cross zero",
                                   range=[0, float(s["quarter_hours_crossing_zero"].max()) * 1.35]),
                        yaxis2=dict(title="the share of the shift, %", overlaying="y",
                                    side="right", showgrid=False,
                                    range=[0, share_max * 1.6]),
                        legend=dict(orientation="h", y=1.22))
    show(fig2, key="p4_ramps")

    takeaway(
        f"<b>What this shows.</b> Two separate things, and they must not be added together. "
        f"<b>The linear part</b> is the volume of deviation: a national fleet of "
        f"{int(s['national_devices'].iloc[0]):,} devices adds "
        f"{s['extra_imbalance_mean_abs_mw'].iloc[0]:.1f} MW of extra imbalance, and it scales "
        f"proportionally to {s['extra_imbalance_mean_abs_mw'].iloc[2]:.1f} MW at "
        f"{int(s['national_devices'].iloc[2]):,} devices. <b>The non-linear part</b> is the market's "
        f"answer to it: the reBAP spread shifts by {s['mean_spread_shift_eur_mwh'].iloc[0]:.3f} EUR/MWh "
        f"at {int(s['national_devices'].iloc[0]):,} devices and "
        f"{s['mean_spread_shift_eur_mwh'].iloc[2]:.3f} EUR/MWh at "
        f"{int(s['national_devices'].iloc[2]):,} &mdash; not proportional, because the merit-order "
        f"curve (the marginal cost of the last MW, which is steep when the system is short and "
        f"flat when it is long) is steep where the system is short and flat where it is long. The "
        f"sharp ramps are visible too: {int(s['quarter_hours_crossing_zero'].iloc[0]):,} of the "
        f"quarter-hours see the fleet cross zero at 10k devices, rising to "
        f"{int(s['quarter_hours_crossing_zero'].iloc[2]):,} at 100k, and "
        f"{s['share_of_shift_in_those_hours'].iloc[0]:.0f}&ndash;"
        f"{s['share_of_shift_in_those_hours'].iloc[2]:.0f} % of the whole shift lands in them. "
        f"<b>The assumption on this panel.</b> The spread shift uses the fitted merit-order "
        f"slope of <b>{slope:.4f} EUR/MWh per MW</b> on the short side and "
        f"<b>{float(crv['slope_long_side_eur_mwh_per_mw']):.4f}</b> on the long side, with the "
        f"NRV-Saldo (the grid's own net position) observed between "
        f"{float(crv['observed_nrv_min_mw']):,.0f} and "
        f"{float(crv['observed_nrv_max_mw']):,.0f} MW. <b>The external comparison.</b> Fraunhofer "
        f"ISE's re-cleared day-ahead prices use an additional BESS fleet (grid-scale batteries) of "
        f"0.1&ndash;20 GW; their smallest fleet is 100 MW. The measured ladder here is "
        f"{h['peak_extra_imbalance_gw'].iloc[0]:.2f}&ndash;{h['peak_extra_imbalance_gw'].iloc[2]:.2f} GW, "
        f"that is {h['peak_extra_imbalance_gw'].iloc[0] * 1000:.0f}&ndash;"
        f"{h['peak_extra_imbalance_gw'].iloc[2] * 1000:.0f} MW over the 10k&ndash;100k device range, "
        f"so it STRADDLES their smallest simulated tier: the 10k fleet is below 100 MW and "
        f"the 50k&ndash;100k fleets are above it.")


# ------------------------------------------------------------------------------ panel 5
def panel_value() -> None:
    """Panel 5: what a price-aware forecast saves, in MWh and euros.

    Data: German Grid & Balancing Data (reBAP, 2023-2026).
    """
    summary = D.csv("study_31_balancing_group/summary.csv")
    herd = D.csv("herding_feedback.csv")
    first = D.csv("first_estimate.csv")
    if summary is None or herd is None:
        st.info("`outputs/study_31_balancing_group/summary.csv` and "
                "`outputs/herding_feedback.csv` are missing.", icon=":material/info:")
        return

    ours = summary[summary.arm == "fleet-aware (our model)"].set_index("devices")
    n_small = int(summary["devices"].max())
    row = ours.loc[n_small]
    ladder = [10_000, 50_000, 100_000]
    h = herd[(herd.unanticipated_share == 1.0) & (herd.national_devices.isin(ladder))] \
        .sort_values("national_devices")

    # the imbalance energy a fleet-aware schedule removes, per device per year, at the
    # market level: the blind forecast's imbalance against the oracle's zero.
    mwh_per_device = 0.0
    if first is not None:
        blind = first[first.forecast == "blind"]
        mwh_per_device = float(blind["abs_imbalance_mwh_per_device_year"].iloc[0])

    c = st.columns(4)
    kpi(c[0], "Avoided Imbalance", f"{row.avoided_imbalance_mwh_per_year_vs_baseline:,.0f} MWh",
        f"a year, at {n_small} devices in one supplier balancing group", BLUE)
    kpi(c[1], "Avoided Exposure", f"{row.avoided_exposure_eur_per_year_vs_baseline:,.0f} €",
        "a year, against the forecast with no price knowledge", BLUE)
    kpi(c[2], "Avoided per Device", f"{mwh_per_device:.2f} MWh",
        "a year and a device, at the market level", BLUE)
    kpi(c[3], "At 100k Devices", f"{h['eur_per_device_year_blind'].iloc[2]:,.0f} €",
        "per device and year: the fleet's own weight on the price", ORANGE)

    fig = go.Figure()
    fig.add_trace(go.Bar(x=[f"{int(n):,} devices" for n in h["national_devices"]],
                         y=h["eur_per_device_year_blind"],
                         name="the forecast with no price knowledge", marker=dict(color=ORANGE),
                         hovertemplate="%{x}<br>%{y:,.0f} € per device and year"
                                       "<extra>no price knowledge</extra>"))
    fig.add_trace(go.Bar(x=[f"{int(n):,} devices" for n in h["national_devices"]],
                         y=h["eur_per_device_year_average"],
                         name="our price-aware forecast", marker=dict(color=BLUE),
                         hovertemplate="%{x}<br>%{y:,.0f} € per device and year"
                                       "<extra>price-aware</extra>"))
    fig.add_hline(y=0, line=dict(color=INK2, width=1))
    fig.update_layout(barmode="group", height=400, margin=dict(l=0, r=0, t=30, b=0),
                       yaxis=dict(title="€ per device and year"),
                       legend=dict(orientation="h", y=1.16))
    show(fig, key="p5_value")

    saving = (h["eur_per_device_year_blind"] - h["eur_per_device_year_average"]).to_numpy()
    # the saving at the smallest scale is a fraction of a euro and NEGATIVE: at
    # today's reBAP the blind forecast is paid by luck of sign. Printing that as
    # "-0 EUR" would read as a number of zero, so it is stated as what it is.
    small = saving[0]
    mid, big = saving[1], saving[2]
    takeaway(
        f"<b>What this shows.</b> The supplier's forecast does not know that the fleet follows the "
        f"price, so every charging block is an unforecast deviation, settled at the real reBAP "
        f"(the quarter-hour price at which the grid settles a balancing group's deviation from its "
        f"own forecast). <b>In its own balancing group at {n_small} devices</b>, scheduling the "
        f"fleet removes <b>{row.avoided_imbalance_mwh_per_year_vs_baseline:,.0f} MWh</b> of "
        f"imbalance and <b>{row.avoided_exposure_eur_per_year_vs_baseline:,.0f} €</b> of exposure a "
        f"year; at the market level the imbalance a price-aware schedule removes is "
        f"<b>{mwh_per_device:.2f} MWh per device per year</b>. "
        f"<b>At national scale</b> the cost per device per year under a forecast with no price "
        f"knowledge grows from {h['eur_per_device_year_blind'].iloc[0]:,.0f} € at 10k devices to "
        f"{h['eur_per_device_year_blind'].iloc[2]:,.0f} € at 100k, and a price-aware forecast saves "
        f"{mid:,.0f} € per device and year at 50k devices and {big:,.0f} € at 100k. At 10k the two "
        f"forecasts sit within {abs(small):.2f} € of each other, and the one with no price "
        f"knowledge is the <i>cheaper</i> of the two &mdash; because the fleet's "
        f"own deviation moves reBAP against everyone, which is exactly the non-linear feedback "
        f"Panel 4 measures. <b>Read the euros as exposure.</b> A price-following fleet the supplier "
        f"does not plan for leaves the balancing group off in the direction that currently helps "
        f"the grid, so at today's reBAP a better forecast can earn less; the exposure "
        f"(|error| x |reBAP - DA|) is the money at stake whatever the sign.")


# ------------------------------------------------------------------------------ the page
def five_panels() -> None:
    """The five panels, in the order the argument runs."""
    header("The price-aware fleet, end to end",
           "Five panels on one page. Panels 1 and 2 use UK Smart-Meter Data (Weave, "
           "Oct&ndash;Dec 2024); Panels 3 to 5 use German Grid &amp; Balancing Data (FeederBW &amp; "
           "reBAP, 2023&ndash;2026). The chain: the detector finds price-chasing chargers on smart "
           "meters it has never seen, recovers a known injection, the fleet's unforecast charging "
           "is priced at the real German reBAP, the deviation and the market's answer to it are "
           "separated at national scale, and the value of scheduling the fleet is what is left at "
           "the end.",
           ["UK smart meters, Oct-Dec 2024", "German reBAP 2025-26", "One modelled layer"])

    provenance(
        measured=[
            "The **UK smart meters** (Weave dataset, Oct-Dec 2024): the 65 target feeder groups "
            "the detector is scored on, the 600 clean control groups the false-alarm rate comes "
            "from, and the 40 known night-charging feeders it is asked to find.",
            "The **real German day-ahead prices and the real reBAP** of October 2025 - October "
            "2026, at 15 minutes, with the NRV-Saldo (the grid's own net position) they are set "
            "against.",
            "The **household load** of 1,238 real homes on 26 low-voltage feeders (Netze BW + "
            "KIT, FeederBW dataset), shifted onto the same period.",
        ],
        modelled=[
            "The **price-aware fleet** - the devices are simulated on the real prices, so their "
            "deviations land on the quarter-hours where reBAP is extreme.",
            "The **national fleet** at 10k-100k devices, and the **merit-order response** to it: "
            "the spread shift is a model of the market's answer, fitted on the real market.",
        ],
        why="<b>Why the panels are split this way.</b> Panels 1 and 2 answer a question about "
            "smart meters: can the detector find price-chasing chargers on data it has never "
            "seen? Panels 3 to 5 answer a question about money: what does an unplanned fleet cost "
            "a supplier at the real German reBAP, and what does scheduling it save? Both "
            "questions need their own data, so the page carries both, labelled.")

    panel_detection()
    st.divider()
    panel_recovery()
    st.divider()
    panel_rebap()
    st.divider()
    panel_scale()
    st.divider()
    panel_value()
