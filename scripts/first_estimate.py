"""First money estimate: imbalance cost of a price-reactive battery fleet.

Real data (once downloaded into data/raw/):
    python scripts/first_estimate.py --da data/raw/smard_day_ahead.csv --rebap data/raw/rebap.csv

Code check on made-up prices (results mean nothing):
    python scripts/first_estimate.py --synthetic
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fleetcast.data import (  # noqa: E402
    align_market, check_price_range, check_quarter_hours, load_rebap, load_smard_day_ahead, synthetic_market,
)
from fleetcast.experiment import run_first_estimate  # noqa: E402
from fleetcast.simulator import FleetConfig  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--da", help="SMARD day-ahead CSV (quarter-hour)")
    ap.add_argument("--rebap", help="netztransparenz reBAP CSV")
    ap.add_argument("--synthetic", action="store_true", help="use made-up prices to test the code")
    ap.add_argument("--devices", type=int, default=1000)
    ap.add_argument("--portfolio-devices", type=int, default=20000, help="scale the result to this many devices")
    args = ap.parse_args()

    if args.synthetic:
        market = synthetic_market()
        print("WARNING: synthetic prices. These numbers only show that the code runs.\n")
    else:
        if not (args.da and args.rebap):
            ap.error("give --da and --rebap, or --synthetic")
        da, rebap = load_smard_day_ahead(args.da), load_rebap(args.rebap)
        for name, s in (("day-ahead", da), ("reBAP", rebap)):
            bad = check_quarter_hours(s)
            print(f"{name}: {len(s)} quarter-hours, {len(bad)} problem days")
            if len(bad):
                print(bad.head(10).to_string(index=False))
        out_of_range = check_price_range(da)
        if len(out_of_range):
            print(f"day-ahead values outside sanity range: {len(out_of_range)}")
        market = align_market(da, rebap)

    print(f"Market data: {market.index.min()} to {market.index.max()} UTC, {len(market)} quarter-hours\n")
    res = run_first_estimate(market, FleetConfig(n_devices=args.devices))
    res["portfolio_eur_year"] = res["eur_per_device_year"] * args.portfolio_devices
    print(res.round(2).to_string())
    print("\nNet settlement per baseline (EUR per device per year; oracle = 0, so this is also the")
    print("difference a perfect price-aware forecast would make). Note how the sign depends on the baseline:")
    for name in ("blind", "average", "lag2", "lag1"):
        print(f"  {name:8s} {res.loc[name, 'eur_per_device_year']:8.2f}")

    out = ROOT / "outputs" / ("first_estimate_synthetic.csv" if args.synthetic else "first_estimate.csv")
    res.to_csv(out)
    print(f"\nSaved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
