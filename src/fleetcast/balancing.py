"""How a herding fleet would move the system imbalance and reBAP.

Historical reBAP comes from a market where almost no home batteries sold back,
so it does not contain the fleet's own effect. This module adds it:

1. Fit, from history, how the reBAP spread (reBAP minus day-ahead price) depends
   on the German system imbalance (NRV-Saldo; positive = system short).
2. Add the part of a national fleet's reaction that balance responsible parties
   did not anticipate to the historical imbalance.
3. Shift each quarter-hour's historical spread by the change the fitted curve
   predicts (delta method: the historical noise around the curve is kept).

Limits: the curve is extrapolated linearly beyond the observed imbalance range,
day-ahead prices are left unchanged (the fleet is assumed not anticipated in the
day-ahead bids), and other market reactions (intraday trading, more reserves)
are ignored. Results are scenarios, not forecasts.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import numpy as np
import pandas as pd


class SpreadCurve:
    """Expected reBAP spread (EUR/MWh) as a function of NRV-Saldo (MW).

    Fitted separately for a long system (NRV < 0) and a short system (NRV >= 0), so the
    step at zero that reBAP shows in the data (about −20 just below, +10 just above) is
    kept instead of being interpolated away. Within each side the binned means are made
    monotone (shorter system -> higher spread); beyond the data the outermost slope is
    extended linearly; between the innermost bin and zero the innermost value is held.
    """

    def __init__(self, nrv_mw: pd.Series, spread: pd.Series, n_bins: int = 40, tail_bins: int = 3,
                 keep_step: bool = True):
        df = pd.DataFrame({"nrv": nrv_mw, "spread": spread}).dropna()
        self.keep_step = keep_step
        if keep_step:
            self.neg = self._side(df[df["nrv"] < 0], n_bins // 2)
            self.pos = self._side(df[df["nrv"] >= 0], n_bins // 2)
        else:  # sensitivity case: one smooth curve through zero, no step
            self.neg = self.pos = self._side(df, n_bins)
        xn, yn = self.neg
        xp, yp = self.pos
        self.slope_lo = (yn[tail_bins] - yn[0]) / (xn[tail_bins] - xn[0])
        self.slope_hi = (yp[-1] - yp[-1 - tail_bins]) / (xp[-1] - xp[-1 - tail_bins])
        self.observed_range = (df["nrv"].min(), df["nrv"].max())

    @staticmethod
    def _side(df: pd.DataFrame, n_bins: int):
        bins = pd.qcut(df["nrv"], n_bins, duplicates="drop")
        g = df.groupby(bins, observed=True).agg(x=("nrv", "mean"), y=("spread", "mean")).sort_values("x")
        return g["x"].to_numpy(), np.maximum.accumulate(g["y"].to_numpy())

    def __call__(self, nrv_mw) -> np.ndarray:
        x = np.asarray(nrv_mw, dtype=float)
        xn, yn = self.neg
        xp, yp = self.pos
        y_neg = np.interp(x, xn, yn)  # holds yn[-1] between the last negative bin and zero
        y_neg = np.where(x < xn[0], yn[0] + self.slope_lo * (x - xn[0]), y_neg)
        y_pos = np.interp(x, xp, yp)  # holds yp[0] between zero and the first positive bin
        y_pos = np.where(x > xp[-1], yp[-1] + self.slope_hi * (x - xp[-1]), y_pos)
        if not self.keep_step:
            y = np.interp(x, xp, yp)
            y = np.where(x < xn[0], yn[0] + self.slope_lo * (x - xn[0]), y)
            return np.where(x > xp[-1], yp[-1] + self.slope_hi * (x - xp[-1]), y)
        return np.where(x < 0, y_neg, y_pos)


def counterfactual_spread(spread: pd.Series, nrv_mw: pd.Series, extra_imbalance_mw: pd.Series, curve: SpreadCurve) -> pd.Series:
    """Historical spread shifted by the curve's response to the extra imbalance.

    extra_imbalance_mw > 0 makes the system shorter (unplanned extra import).
    """
    shift = curve(nrv_mw + extra_imbalance_mw) - curve(nrv_mw)
    return spread + shift
