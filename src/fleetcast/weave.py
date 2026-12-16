"""The Weave smart-meter data (GB, 2024): the settlement periods and their units.

The Weave series are Wh per HALF HOUR (48 readings a day - the daily aggregate's total
is exactly the sum of a feeder's readings, ratio 1.00000). The model works on the
German pipeline's grid: a quarter-hour, with the German y in MW.

Two conversions meet here, and getting either wrong silently rescales every fitted
device count:

  the energy -> power conversion. A half hour of V Wh is a MEAN POWER of
      (V / 0.5 h) W = 2V W,
  so the quarter-hour slot that covers it carries 2V/1e6 MW. Dividing V by 1e6 alone
  treats the settlement period's energy as if it were already a power, and yields HALF
  the feeder's true power - which halves every claimed device count while leaving the
  INJECTION arms untouched (those add library curves, already in MW, to the same y).

  the settlement-period placement. A period is labelled by its END: the period ending
  01:30 covers 01:00-01:30, i.e. the two quarter-hours ending 01:15 and 01:30. So the
  value moves 15 minutes before its label and is repeated over the slots it covers.
  Nothing is invented, which is the same treatment the German hourly day-ahead price
  gets.

The unit test (tests/test_core.py) pins the conversion against the daily aggregate,
which is an independent accumulator over the same meters.
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import pandas as pd

# the Weave settlement period is half an hour
SETTLEMENT_HOURS = 0.5


def settlement_periods(s: pd.Series, index: pd.DatetimeIndex) -> pd.Series:
    """A settlement-period series on the quarter-hour grid the pipeline runs on.

    The period is labelled by its END: the period ending 01:30 covers 01:00-01:30, so
    the value moves 15 minutes before its label and is repeated over the slots it
    covers. Nothing is invented - the same treatment the German hourly day-ahead price
    gets.

    The values keep their own unit (Wh per settlement period); convert them with
    `settlement_mw`."""
    s = s.sort_index()
    # the value moves to 15 minutes before its label (reindexing by a shifted index
    # would align by label and return nothing)
    shifted = pd.Series(s.to_numpy(), index=s.index - pd.Timedelta(minutes=15))
    return shifted.reindex(index).ffill().bfill()


def settlement_mw(s: pd.Series, index: pd.DatetimeIndex) -> pd.Series:
    """A settlement-period series (Wh per half hour) as the feeder's MEAN POWER in MW.

    A half hour of V Wh is a mean power of (V / 0.5 h) W, so the quarter-hour slot
    that covers it carries 2V/1e6 MW. The factor of two is the whole point: the
    pipeline's y is a POWER (the German y is the feeders' quarter-hour mean power in
    kW, divided by 1000), so a settlement period's energy must be converted with its
    duration, not divided by 1e6 on its own."""
    return settlement_periods(s, index) * (1.0 / SETTLEMENT_HOURS) / 1e6
