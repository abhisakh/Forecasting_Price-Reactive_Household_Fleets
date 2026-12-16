"""Turn forecast errors into euros at the real imbalance price.

For each quarter-hour, with power in MW:
    imbalance (MWh) = (actual - bought) * 0.25
    cost (EUR)      = imbalance * (reBAP - day-ahead price)

Short (actual > bought): the missing energy is paid at reBAP instead of the
day-ahead price. Long (actual < bought): the surplus, already paid at the
day-ahead price, is settled at reBAP. The same formula covers both; a
positive result is a cost to the supplier.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import pandas as pd

DT_H = 0.25


def imbalance_cost(actual_mw: pd.Series, bought_mw: pd.Series, da: pd.Series, rebap: pd.Series) -> pd.Series:
    imbalance_mwh = (actual_mw - bought_mw) * DT_H
    return imbalance_mwh * (rebap - da)


def summarize(cost: pd.Series, actual_mw: pd.Series, bought_mw: pd.Series, n_devices: int) -> dict:
    days = cost.index.tz_convert("Europe/Berlin").normalize().nunique()
    per_year = 365.25 / days
    total = cost.sum()
    return {
        "days": days,
        "total_eur": total,
        "eur_per_device_year": total / n_devices * per_year,
        "abs_imbalance_mwh_per_device_year": (actual_mw - bought_mw).abs().sum() * DT_H / n_devices * per_year,
    }
