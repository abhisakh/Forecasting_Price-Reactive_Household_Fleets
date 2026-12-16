"""Plot the Weave candidates: the price time series with the meters' charging marked.

And the decisive test: does the charging MOVE with the day's cheapest hours? That is
the property a price-steered device has and a device on a fixed window does not (the
StoreNet lesson): the centroid of the feeder's import, against the centroid of the
day's cheapest hours.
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

ROOT = Path("/Users/abhisakhsarma/Software_Engineering/DSR/Forecasting_Price-Reactive_Household_Fleets")
OUT = ROOT / "outputs" / "study_19_weave_dynamic_tariff"
BLUE, ORANGE, GREEN, GREY, RED = "#1f77b4", "#ff7f0e", "#2ca02c", "#888888", "#d62728"


def load_price() -> pd.Series:
    df = pd.read_csv(ROOT / "data/external/ember/United Kingdom.csv")
    df["ts"] = pd.to_datetime(df["Datetime (UTC)"], utc=True)
    return df.set_index("ts")["Price (EUR/MWhe)"].astype(float).resample("h").mean()


def movement_test(px: pd.Series, s: pd.DataFrame) -> pd.DataFrame:
    """For one feeder: each day, the centroid (clock hour) of its import, and the
    centroid of the day's 6 cheapest hours. A price-steered device's centroid follows
    the cheap window's; a device on a fixed window does not."""
    rows = []
    w = s.set_index("ts")["total_consumption_active_import"] / 1000.0
    local = w.index.tz_convert("Europe/London")
    day = local.normalize()
    for d, g in w.groupby(day):
        if len(g) < 40 or g.sum() <= 0:
            continue
        p = px.reindex(g.index.floor("h")).to_numpy()
        ok = np.isfinite(p)
        if ok.sum() < 12:
            continue
        cheap = pd.Series(p[ok], index=g.index[ok].floor("h")).nsmallest(6)
        cen_cheap = float(cheap.index.hour.to_numpy().mean())
        hours = g.index.hour.to_numpy()
        wts = g.to_numpy()
        cen_imp = float((wts * hours).sum() / wts.sum())
        rows.append({"day": d, "centroid_import": cen_imp, "centroid_cheap": cen_cheap})
    out = pd.DataFrame(rows)
    if len(out) > 30:
        out["diff"] = out.centroid_import - out.centroid_cheap
    return out


def main() -> None:
    px = load_price()
    per = pd.read_csv(OUT / "per_feeder.csv", index_col=0)
    per = per[per.days >= 60]
    series = pd.read_csv(ROOT / "data/external/weave/series.csv")
    series["ts"] = pd.to_datetime(series["data_collection_log_timestamp"], utc=True)

    picks = per.sort_values("disc_mean", ascending=False).head(5)
    # the control: a median feeder, to show what an ordinary one looks like
    _s = per[(per.devices >= 8) & (per.devices <= 40)].share6_mean
    median_fid = _s.index[int(np.argsort(_s.to_numpy())[len(_s) // 2])]
    control = per.loc[[median_fid]]

    # ---- the movement test on every candidate we have the series for
    have = [f for f in series.lv_feeder_unique_id.unique() if f in per.index]
    rows = []
    for f in have:
        s = series[series.lv_feeder_unique_id == f]
        mt = movement_test(px, s)
        if len(mt) > 30 and "diff" in mt:
            rows.append({"feeder": f, "days": len(mt),
                         "centroid_import": mt.centroid_import.mean(),
                         "centroid_cheap": mt.centroid_cheap.mean(),
                         "diff_mean": mt["diff"].mean(), "diff_std": mt["diff"].std(),
                         "corr_diff_price": np.nan})
    mt = pd.DataFrame(rows)
    # does the centroid track the day's cheap window day to day? (the correlation of the
    # import centroid with the cheap-window centroid, after the mean is removed)
    for i, f in enumerate(mt.feeder):
        s = series[series.lv_feeder_unique_id == f]
        m = movement_test(px, s)
        if len(m) > 30:
            mt.loc[i, "corr_centroids"] = float(m.centroid_import.corr(m.centroid_cheap))
            mt.loc[i, "diff_std"] = float(m["diff"].std())
    mt.to_csv(OUT / "movement_test.csv", index=False, float_format="%.4f")
    print("=== the movement test: does the import centroid follow the day's cheapest hours? ===")
    print(mt[["feeder", "days", "centroid_import", "centroid_cheap", "diff_mean",
              "diff_std", "corr_centroids"]].round(3).to_string(index=False))

    # ---- the figure
    fig = plt.figure(figsize=(15, 12.5))
    gs = fig.add_gridspec(4, 2, height_ratios=[1.25, 1.0, 1.0, 1.0], hspace=0.55, wspace=0.22)

    ax = fig.add_subplot(gs[0, 0])
    share = per["share6_mean"].dropna()
    ax.hist(share, bins=120, color=BLUE, alpha=0.8, edgecolor="none")
    ax.axvline(6 / 24, color=RED, lw=1.5, ls="--")
    ax.text(6 / 24, ax.get_ylim()[1] * 0.9, " chance (6 of 24 h)", color=RED, fontsize=9)
    for f, row in picks.iterrows():
        ax.axvline(row.share6_mean, color=ORANGE, lw=1.2, alpha=0.9)
    ax.set_xlabel("share of the feeder's daily import in the day's 6 cheapest hours")
    ax.set_ylabel("LV feeders")
    ax.set_title(f"{len(share):,} GB LV feeders (SSEN, Jun-Aug 2026):\nmost land at chance; a thin "
                 f"tail does not", fontsize=11)
    ax.grid(alpha=0.25)

    ax = fig.add_subplot(gs[0, 1])
    ax.scatter(per["share6_mean"], per["disc_mean"], s=3, color=BLUE, alpha=0.25)
    ax.scatter(picks["share6_mean"], picks["disc_mean"], s=80, color=ORANGE, zorder=3,
               edgecolor="white", linewidth=1.2, label="the candidates")
    ax.axhline(0, color=GREY, lw=1)
    ax.axvline(6 / 24, color=RED, lw=1.2, ls="--")
    ax.set_xlabel("share of the daily import in the day's 6 cheapest hours")
    ax.set_ylabel("price discount vs the day's mean price")
    ax.set_title("Feeders that concentrate in the cheap hours\ndo pay less than the day's average",
                 fontsize=11)
    ax.legend(loc="upper left", fontsize=9)
    ax.grid(alpha=0.25)

    panels = list(picks.iterrows()) + [(median_fid, control.iloc[0])]
    for i, (f, row) in enumerate(panels):
        ax = fig.add_subplot(gs[1 + i // 2, i % 2])
        s = series[series.lv_feeder_unique_id == f]
        if s.empty:
            continue
        w = (s.set_index("ts")["total_consumption_active_import"] / 1000.0).sort_index()
        local = w.index.tz_convert("Europe/London")
        day = local[0].normalize()
        end = day + pd.Timedelta(days=4)
        sl = (w.index >= day.tz_convert("UTC")) & (w.index <= end.tz_convert("UTC"))
        p = px.loc[(px.index >= day.tz_convert("UTC")) & (px.index <= end.tz_convert("UTC"))]
        for d in pd.date_range(day, day + pd.Timedelta(days=3), freq="D"):
            vals = px.loc[d:d + pd.Timedelta(hours=23)]
            if len(vals) < 12:
                continue
            cheap = vals.nsmallest(6)
            ax.axvspan(cheap.index[0], cheap.index[-1], color=BLUE, alpha=0.12, lw=0)
        ax.plot(p.index, p.to_numpy(), color=BLUE, lw=1.6)
        tw = ax.twinx()
        win = w[sl]
        tw.bar(win.index, win.to_numpy(), width=0.02, color=ORANGE, alpha=0.85)
        tw.set_ylabel("kW")
        ax.set_ylabel("EUR/MWh", color=BLUE)
        ax.tick_params(axis="y", labelcolor=BLUE)
        tag = "CONTROL: an ordinary feeder - " if i == len(panels) - 1 else ""
        ax.set_title(f"{tag}{f}  ({int(row.devices)} meters)\nshare in the day's 6 cheapest hours "
                     f"{row.share6_mean:.2f} (chance 0.25), price discount {row.disc_mean:+.1%}",
                     fontsize=9.5)
        ax.grid(alpha=0.25)
        ax.xaxis.set_major_locator(matplotlib.dates.HourLocator(byhour=[0, 12]))
        ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%d %b %H:%M"))
        for lbl in ax.get_xticklabels():
            lbl.set_fontsize(8)
        if i == len(panels) - 1:
            ax.set_xlabel("date (shaded = each day's cheapest 6 hours)")

    fig.suptitle("Real meters, real prices: the price-aware tail in the GB smart-meter data",
                 fontsize=13, y=0.997)
    fig.savefig(OUT / "weave_price_aware.png", dpi=105, bbox_inches="tight")
    print(f"\nsaved {OUT/'weave_price_aware.png'}")


if __name__ == "__main__":
    main()
