"""Study F machinery: settle the forecasters' errors in euros at the real 2025-26 reBAP.

The real FeederBW load (Apr 2023 - Mar 2025) is shifted forward by 104 weeks (728 days), so it
covers the period with 15-minute day-ahead prices and reBAP (Oct 2025 - Oct 2026) and every
weekday stays a weekday. The household load, its own solar and temperature stay real and
consistent: the normal forecast uses the solar forecast and temperature of the load's ORIGINAL
days. The herd and the library curves react to the REAL 2025-26 prices, and errors are settled at
the REAL reBAP of the same quarter-hours.

Kept: the herd reacts to the same public price as the whole market, so its errors land on the
quarter-hours where reBAP is extreme. Lost: the link between these streets' own solar errors and
the national imbalance (the load is from other years). Holidays and clock changes of the shifted
load follow the original years (a few days per year are off).
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import numpy as np
import pandas as pd

from . import realdata as rd
from . import realstudy as rs
from .balancing import SpreadCurve, counterfactual_spread
from .data import load_rebap, load_smard_day_ahead
from .strategies import virtual_battery_responses

SHIFT = pd.Timedelta(days=728)


def load_market() -> pd.DataFrame:
    raw = rd.RAW
    return pd.concat([load_smard_day_ahead(raw / "smard_day_ahead.csv").rename("da"),
                      load_rebap(raw / "rebap.csv").rename("rebap"),
                      load_rebap(raw / "nrv_saldo.csv", value_col="Deutschland").rename("nrv")],
                     axis=1, join="inner").dropna()


def load_shifted() -> tuple[rs.RealData, pd.DataFrame]:
    """RealData on the 2025-26 calendar (real load shifted by 104 weeks) + the market frame."""
    base = rs.load_real()
    market = load_market()
    idx = base.y_real.index + SHIFT
    keep = idx.isin(market.index)
    idx = idx[keep]
    y = pd.Series(base.y_real.to_numpy()[keep], index=idx)
    pv = pd.Series(base.pv_fc.to_numpy()[keep], index=idx)      # the load's own days
    temp = pd.Series(base.temp.to_numpy()[keep], index=idx)
    price = market["da"].reindex(idx)
    resp = virtual_battery_responses(price, pv, None)[list(rs.PRICE_STRATEGIES)]
    data = rs.RealData(y, base.homes, price, pv, temp, resp, base.battery_kw_mean, base.filled_share)
    return data, market.reindex(idx)


def euros(y: pd.Series, fc: pd.Series, market: pd.DataFrame, keep: np.ndarray, homes: int,
          herd_per_device_mw: pd.Series | None = None, national: int = 100_000, unplanned: float = 0.5) -> dict:
    """EUR per home per year: signed cost at historical reBAP, signed cost if a national herd of
    `national` devices (share `unplanned` not planned by their suppliers) had shifted reBAP, and
    the exposure sum |error| x |reBAP - DA| (a risk measure that does not depend on the sign)."""
    err = (y - fc)[keep]
    m = market[keep]
    spread = m["rebap"] - m["da"]
    years = keep.sum() / 96 / 365.25
    out = {"eur_hist_rebap": float((err * 0.25 * spread).sum() / years / homes),
           "eur_exposure": float((err.abs() * 0.25 * spread.abs()).sum() / years / homes)}
    if herd_per_device_mw is not None:
        curve = SpreadCurve(market["nrv"], market["rebap"] - market["da"])
        sp_h = counterfactual_spread(market["rebap"] - market["da"], market["nrv"],
                                     herd_per_device_mw * national * unplanned, curve)[keep]
        out[f"eur_{national // 1000}k_herd"] = float((err * 0.25 * sp_h).sum() / years / homes)
    return out
