"""Build data/places/geonames_cities1000.csv.gz, the town list behind the people-at-risk counts.

Source: GeoNames cities1000.zip (CC BY 4.0), downloaded to data/raw/geonames/.

GeoNames sometimes lists one urban area twice: a city district or neighbourhood carrying
the population of the whole city (e.g. "Rasapudipalem" with Greater Visakhapatnam's
1.7 million, 13 km from Visakhapatnam itself), or a metro's districts alongside the metro
total (Pudong inside Shanghai). Counting both would double the people at risk, so:

* sections, historical, abandoned and destroyed places are dropped;
* a town or district within 15 km of a higher-ranking administrative seat in the same country
  that claims more people than the seat (up to 3x) is the same urban area listed twice: it is
  merged into the seat, which keeps its own name and the larger population;
* a seat within 15 km of a town at least 3x its size is a district of that city (Brooklyn in
  New York City) and is dropped;
* a district-level seat (PPLA3/PPLA4) within 15 km of a city at least twice its size is a
  district of that city and is dropped.

Separate neighbouring cities (Howrah beside Kolkata, Rawalpindi beside Islamabad, Quezon City
beside Manila) are kept.

    .venv/bin/python scripts/catalog/build_town_table.py
"""
from __future__ import annotations

import csv
import gzip
import io
import math
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "data" / "raw" / "geonames" / "cities1000.zip"
OUT = ROOT / "data" / "places" / "geonames_cities1000.csv.gz"
SKIP = {"PPLX", "PPLH", "PPLQ", "PPLW", "PPLCH"}
RANK = {"PPLC": 0, "PPLA": 1, "PPLA2": 2, "PPLA3": 3, "PPLA4": 4}
NEAR_KM = 15.0


def load() -> list[dict]:
    rows = []
    with zipfile.ZipFile(SOURCE) as z, z.open("cities1000.txt") as fh:
        for line in io.TextIOWrapper(fh, encoding="utf-8"):
            f = line.rstrip("\n").split("\t")
            pop = int(f[14] or 0)
            if pop < 1000 or f[7] in SKIP:
                continue
            rows.append({"name": f[2] or f[1], "lat": float(f[4]), "lon": float(f[5]), "population": pop,
                         "country": f[8], "code": f[7], "rank": RANK.get(f[7], 9)})
    return rows


def dedupe(rows: list[dict]) -> tuple[list[dict], list[tuple[str, str]]]:
    lat = np.array([r["lat"] for r in rows])
    lon = np.array([r["lon"] for r in rows])
    pop = np.array([r["population"] for r in rows], dtype=float)
    rank = np.array([r["rank"] for r in rows])
    order = np.argsort(lat)
    lat_sorted = lat[order]
    dropped = np.zeros(len(rows), dtype=bool)
    merged: list[tuple[str, str]] = []
    # Seats first, highest rank and largest first, so each absorbs the places around it.
    seats = sorted(np.where(rank <= 4)[0], key=lambda i: (rank[i], -pop[i]))
    dlat = NEAR_KM / 111.2
    for q in seats:
        if dropped[q]:
            continue
        lo, hi = np.searchsorted(lat_sorted, [lat[q] - dlat, lat[q] + dlat])
        idx = order[lo:hi]
        idx = idx[(idx != q) & ~dropped[idx] & (rank[idx] > rank[q])]
        if not idx.size:
            continue
        dx = (((lon[idx] - lon[q] + 180) % 360) - 180) * 111.2 * math.cos(math.radians(lat[q]))
        dy = (lat[idx] - lat[q]) * 111.2
        near = idx[np.hypot(dx, dy) <= NEAR_KM]
        for p in near:
            if rows[p]["country"] != rows[q]["country"]:
                continue
            if pop[p] >= 3 * pop[q]:
                # The seat is a district of a much bigger city (Brooklyn in New York City).
                dropped[q] = True
                merged.append((rows[q]["name"], rows[p]["name"]))
                break
            neighbourhood = rank[p] > 2 and pop[p] >= pop[q]
            district = rank[p] in (3, 4) and pop[q] >= 2 * pop[p]
            if neighbourhood or district:
                if neighbourhood:
                    pop[q] = pop[p]
                dropped[p] = True
                merged.append((rows[p]["name"], rows[q]["name"]))
    out = []
    for i, r in enumerate(rows):
        if not dropped[i]:
            out.append({**r, "population": int(pop[i])})
    return out, merged


def main() -> None:
    rows = load()
    kept, merged = dedupe(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT, "wt", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "lat", "lon", "population", "country"])
        for r in kept:
            w.writerow([r["name"], round(r["lat"], 3), round(r["lon"], 3), r["population"], r["country"]])
    before, after = sum(r["population"] for r in rows), sum(r["population"] for r in kept)
    print(f"{len(rows):,} places -> {len(kept):,}; {len(merged):,} merged or dropped; "
          f"people {before / 1e9:.2f}B -> {after / 1e9:.2f}B")
    for name in ("Rasapudipalem", "Visakhapatnam", "Howrah", "Thane", "Pudong", "New York City", "Brooklyn",
                 "Shenzhen", "Tai Po", "Ho Chi Minh City", "Quezon City", "Rawalpindi", "New Taipei City"):
        hit = [m for m in merged if m[0] == name]
        print(f"  {name}: {'merged into ' + hit[0][1] if hit else 'kept'}")


if __name__ == "__main__":
    main()
