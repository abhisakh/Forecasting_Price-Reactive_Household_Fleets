"""Real-data check: did German low-voltage feeders already respond to the day-ahead price
in 2023-25, and does the response grow with battery or EV-charger capacity per home?

Data: 26 residential FeederBW feeders (outputs/feederbw/study_c_feeders.csv), hourly
DE-LU day-ahead prices, ICON-D2 weather per feeder. See docs/DATA_SOURCES.md.

Method (per feeder, hourly, load in kW per home):
  load = hour x day-type x season effects           (288 dummies; normal daily routine)
       + radiation x hour-of-day                    (own PV and self-consumption batteries)
       + heating degrees x 4 day-periods            (heat pumps, electric heating)
       + b_dp  * (price - that day's mean price)    [per 100 EUR/MWh]
       + b_neg * (price < 0)
A price-aware fleet draws MORE when the price is low within the day, so b_dp < 0 and
b_neg > 0. Standard errors are clustered by day. Sunshine and low prices go together, so
radiation must be controlled; the lag between the weather stamps and the load is chosen
from the data first (ICON-D2 radiation may be a mean over the previous hour).

Then, across feeders: does b_dp (and b_neg) scale with battery kW or EV kW per home?
And within feeders: did b_dp change from year 1 (Apr 23 - Mar 24) to year 2 (Apr 24 - Mar 25)
as batteries were added?

Run: python scripts/feeder_price_response.py
Out: outputs/feederbw/price_response_per_feeder.csv, price_response_summary.txt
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
from fleetcast import realdata as rd  # noqa: E402

OUT = ROOT / "outputs/feederbw"
SEASON = {12: 0, 1: 0, 2: 0, 3: 1, 4: 1, 5: 1, 6: 2, 7: 2, 8: 2, 9: 3, 10: 3, 11: 3}


def design(index: pd.DatetimeIndex, price: pd.Series, ghi: pd.Series, temp: pd.Series,
           with_price: bool = True, pv: str = "linear") -> tuple[np.ndarray, list[str]]:
    loc = index.tz_convert("Europe/Berlin")
    hour = np.asarray(loc.hour)
    cell = hour * 12 + rd.day_type(index).to_numpy() * 4 + np.vectorize(SEASON.get)(loc.month)
    D = pd.get_dummies(pd.Categorical(cell, categories=range(288))).to_numpy(float)
    keep = D.sum(0) > 0
    cols = [D[:, keep]]
    names = [f"cell{c}" for c in np.arange(288)[keep]]
    g = ghi.to_numpy() / 100.0
    for h in range(5, 22):
        cols.append((g * (hour == h))[:, None]); names.append(f"ghi_h{h}")
        if pv == "flex":  # curvature (inverter clipping) and cell temperature
            cols.append((g ** 2 * (hour == h))[:, None]); names.append(f"ghi2_h{h}")
            cols.append((g * temp.to_numpy() / 10 * (hour == h))[:, None]); names.append(f"ghiT_h{h}")
    hdd = np.clip(16.0 - temp.to_numpy(), 0, None) / 10.0
    for lo, hi in [(0, 6), (6, 12), (12, 18), (18, 24)]:
        cols.append((hdd * ((hour >= lo) & (hour < hi)))[:, None]); names.append(f"hdd_{lo}_{hi}")
    if with_price:
        day = pd.Index(loc.date)
        p = price.to_numpy()
        dp = (p - pd.Series(p).groupby(day).transform("mean").to_numpy()) / 100.0
        cols += [dp[:, None], (p < 0).astype(float)[:, None]]
        names += ["b_dp", "b_neg"]
    return np.hstack(cols), names


def ols_cluster(X: np.ndarray, y: np.ndarray, groups: np.ndarray):
    XtX_inv = np.linalg.pinv(X.T @ X)
    beta = XtX_inv @ X.T @ y
    u = y - X @ beta
    S = pd.DataFrame(X * u[:, None]).groupby(groups).sum().to_numpy()
    V = XtX_inv @ (S.T @ S) @ XtX_inv
    G, n, k = len(S), len(y), X.shape[1]
    V *= G / (G - 1) * (n - 1) / (n - k)
    return beta, np.sqrt(np.clip(np.diag(V), 0, None)), u


def fit_feeder(y: pd.Series, price, ghi, temp, pv: str = "linear", hours=None):
    ok = y.notna() & price.notna() & ghi.notna() & temp.notna()
    if hours is not None:
        ok &= np.isin(y.index.tz_convert("Europe/Berlin").hour, hours)
    idx = y.index[ok]
    X, names = design(idx, price[idx], ghi[idx], temp[idx], pv=pv)
    groups = np.asarray(idx.tz_convert("Europe/Berlin").date)
    beta, se, u = ols_cluster(X, y[idx].to_numpy(), groups)
    i, j = names.index("b_dp"), names.index("b_neg")
    r2 = 1 - (u ** 2).sum() / ((y[idx] - y[idx].mean()) ** 2).sum()
    return dict(b_dp=beta[i], se_dp=se[i], b_neg=beta[j], se_neg=se[j], r2=r2, n=int(ok.sum()))


def best_lag(y: pd.Series, ghi: pd.Series) -> int:
    """Hours to shift radiation so it best matches the (negative) PV signal in the load."""
    out = {}
    for lag in (-1, 0, 1):
        g = ghi.shift(lag)
        ok = y.notna() & g.notna() & (g > 0)
        out[lag] = np.corrcoef(y[ok], g[ok])[0, 1]
    return min(out, key=out.get), out


def wls_slope(x: np.ndarray, b: np.ndarray, se: np.ndarray) -> tuple[float, float]:
    w = 1 / se ** 2
    X = np.column_stack([np.ones_like(x), x])
    A = np.linalg.inv(X.T @ (X * w[:, None]))
    coef = A @ X.T @ (w * b)
    resid = b - X @ coef
    s2 = (w * resid ** 2).sum() / (len(b) - 2)  # allow extra scatter between feeders
    return coef[1], np.sqrt(max(s2, 1.0) * A[1, 1])


def main() -> None:
    sel = rd.study_c_feeders()
    meta = pd.read_csv(OUT / "feeder_selection.csv", index_col=0)
    hourly = rd.to_hourly(rd.load_feeders_15min()[sel.index.tolist()])
    price = rd.load_prices_hourly().reindex(hourly.index)
    w = rd.load_weather_hourly()

    # weather lag, from the five feeders with most PV per home
    pv_rank = (meta.loc[sel.index, "PV_systems_kW"] / sel["housing_units"]).sort_values()
    votes = {}
    for f in pv_rank.index[-5:]:
        wf = w[w.feeder == f].set_index("timestamp_UTC").reindex(hourly.index)
        lag, corr = best_lag(hourly[f], wf["ghi_W_m2"])
        votes[lag] = votes.get(lag, 0) + 1
        print(f"lag check feeder {f}: corr by lag {({k: round(v, 3) for k, v in corr.items()})}")
    lag = max(votes, key=votes.get)
    print(f"radiation shift used: {lag} h (votes {votes})\n")

    rows = []
    for f in sel.index:
        units = sel.loc[f, "housing_units"]
        y = hourly[f] / units
        wf = w[w.feeder == f].set_index("timestamp_UTC").reindex(hourly.index)
        ghi, temp = wf["ghi_W_m2"].shift(lag), wf["air_temperature_C"]
        r = dict(feeder=f, homes=units, group=sel.loc[f, "group"],
                 bat_kW_home=meta.loc[f, "batteries_kW"] / units,
                 ev_kW_home=meta.loc[f, "EV_chargers_kW"] / units,
                 pv_kW_home=meta.loc[f, "PV_systems_kW"] / units,
                 bat_growth_kW_home=meta.loc[f, "batteries_growth_kW"] / units)
        r.update(fit_feeder(y, price, ghi, temp))
        for tag, kw in [("flex", dict(pv="flex")), ("night", dict(hours=[22, 23, 0, 1, 2, 3, 4, 5]))]:
            fv = fit_feeder(y, price, ghi, temp, **kw)
            for k in ["b_dp", "se_dp", "b_neg", "se_neg"]:
                r[f"{k}_{tag}"] = fv[k]
        for name, lo, hi in [("y1", "2023-04-01", "2024-04-01"), ("y2", "2024-04-01", "2025-04-01")]:
            m = (y.index >= pd.Timestamp(lo, tz="Europe/Berlin")) & (y.index < pd.Timestamp(hi, tz="Europe/Berlin"))
            fy = fit_feeder(y[m], price[m], ghi[m], temp[m])
            r[f"b_dp_{name}"], r[f"se_dp_{name}"] = fy["b_dp"], fy["se_dp"]
        rows.append(r)
        print(f"feeder {f:3d} ({r['group']:13s}) bat {r['bat_kW_home']:.2f} ev {r['ev_kW_home']:.2f} kW/home: "
              f"b_dp {1000*r['b_dp']:+6.1f} ± {1000*r['se_dp']:4.1f} W/home per 100 EUR/MWh, "
              f"b_neg {1000*r['b_neg']:+6.1f} ± {1000*r['se_neg']:4.1f} W/home, R2 {r['r2']:.2f}")
    res = pd.DataFrame(rows).set_index("feeder")
    res.to_csv(OUT / "price_response_per_feeder.csv", float_format="%.5f")

    lines = [f"Real price-response check, {len(res)} residential FeederBW feeders, Apr 2023 - Mar 2025",
             f"radiation shift {lag} h; units: W per home per 100 EUR/MWh (b_dp), W per home (b_neg)", ""]
    for g, d in res.groupby("group"):
        wdp = 1 / d.se_dp ** 2; wng = 1 / d.se_neg ** 2
        lines.append(f"{g:14s} n={len(d):2d}  pooled b_dp {1000*(d.b_dp*wdp).sum()/wdp.sum():+6.1f} ± {1000/np.sqrt(wdp.sum()):.1f}"
                     f"   pooled b_neg {1000*(d.b_neg*wng).sum()/wng.sum():+6.1f} ± {1000/np.sqrt(wng.sum()):.1f}")
    for tag, label in [("flex", "flexible PV control"), ("night", "night only 22-06 (no PV)")]:
        lines.append(f"\n{label}:")
        for g, d in res.groupby("group"):
            wdp = 1 / d[f"se_dp_{tag}"] ** 2
            line = (f"{g:14s} pooled b_dp {1000*(d[f'b_dp_{tag}']*wdp).sum()/wdp.sum():+6.1f} ± {1000/np.sqrt(wdp.sum()):.1f}")
            if tag != "night":
                wng = 1 / d[f"se_neg_{tag}"] ** 2
                line += f"   pooled b_neg {1000*(d[f'b_neg_{tag}']*wng).sum()/wng.sum():+6.1f} ± {1000/np.sqrt(wng.sum()):.1f}"
            lines.append(line)
        for x in ["bat_kW_home", "ev_kW_home", "pv_kW_home"]:
            sl, sse = wls_slope(res[x].to_numpy(), res[f"b_dp_{tag}"].to_numpy(), res[f"se_dp_{tag}"].to_numpy())
            lines.append(f"  across feeders, per 1 kW/home of {x:12s}: b_dp {1000*sl:+6.1f} ± {1000*sse:.1f}")
    lines.append("")
    for x in ["bat_kW_home", "ev_kW_home", "pv_kW_home"]:
        s, se = wls_slope(res[x].to_numpy(), res.b_dp.to_numpy(), res.se_dp.to_numpy())
        s2, se2 = wls_slope(res[x].to_numpy(), res.b_neg.to_numpy(), res.se_neg.to_numpy())
        lines.append(f"across feeders, per 1 kW/home of {x:12s}: b_dp {1000*s:+6.1f} ± {1000*se:.1f}   "
                     f"b_neg {1000*s2:+6.1f} ± {1000*se2:.1f}")
    d = res.b_dp_y2 - res.b_dp_y1
        # change in price response vs battery added per home
    s, se = wls_slope(res.bat_growth_kW_home.to_numpy(), d.to_numpy(),
                      np.sqrt(res.se_dp_y1 ** 2 + res.se_dp_y2 ** 2).to_numpy())
    lines.append(f"year2 - year1 change in b_dp per 1 kW/home battery added: {1000*s:+6.1f} ± {1000*se:.1f}")
    lines += ["", "Reading: a price-aware fleet gives b_dp < 0 (more load when cheap within the day) and",
              "b_neg > 0. A slope across feeders that is negative for b_dp / positive for b_neg would",
              "mean the response grows with that equipment. ± is one standard error."]
    txt = "\n".join(lines)
    (OUT / "price_response_summary.txt").write_text(txt + "\n")
    print("\n" + txt)


if __name__ == "__main__":
    main()
