"""Fetch the StoreNet (Ireland, Figshare) dataset: 20 households' power series + weather + README.

StoreNet is an energy community in Dingle, Ireland (2020), 1-minute resolution, with per
household: active consumption, PV generation, grid import, grid export, battery CHARGING,
battery DISCHARGING and state of charge. The batteries are sonnen units, and the community
ran peer-to-peer energy trading - so this is the one public dataset with a real household
battery whose charging behaviour can be measured and classified.

Run: .venv/bin/python scripts/fetch_storenet.py
"""
from __future__ import annotations

# Copyright (c) 2026 Abhisakh Sarma. All rights reserved.
# SPDX-License-Identifier: LicenseRef-AbhisakhSarma
# Reuse requires written permission; see LICENSE. Third-party data keeps its own licence.

import json
import sys
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "external" / "storenet"
COLLECTION = 6829134
WANT = {f"H{i}_W" for i in range(1, 21)} | {"Weather data", "Read me"}


def api(url: str) -> dict:
    with urlopen(url) as fh:
        return json.loads(fh.read().decode())


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    arts = api(f"https://api.figshare.com/v2/collections/{COLLECTION}/articles?page_size=100")
    plan = []
    for a in arts:
        if a["title"] not in WANT:
            continue
        detail = api(f"https://api.figshare.com/v2/articles/{a['id']}")
        for f in detail.get("files", []):
            plan.append((f["name"], f["download_url"], f["size"]))

    print(f"{len(plan)} files to fetch")
    for name, url, size in plan:
        dest = OUT / name
        if dest.exists() and dest.stat().st_size == size:
            print(f"  have {name}")
            continue
        print(f"  fetching {name} ({size / 1e6:.1f} MB)", flush=True)
        with urlopen(url) as fh, dest.open("wb") as out:
            while chunk := fh.read(1 << 20):
                out.write(chunk)
    print(f"\nSaved to {OUT}")
    for p in sorted(OUT.iterdir()):
        print(f"  {p.name:16s} {p.stat().st_size / 1e6:8.1f} MB")


if __name__ == "__main__":
    sys.exit(main())
