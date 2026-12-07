"""Shrink NOAA ETOPO 2022 (60 arc-second, sampled every 0.1 degree) into data/places/etopo_0p1.npz.

Source: NOAA NCEI ETOPO 2022 via the PIFSC ERDDAP server (dataset ETOPO_2022_v1_60s), public domain.
Stores whole-metre heights (clipped to -2000..50 m) as int16 on a 1800 x 3600 grid (row 0 = southernmost), longitudes -180..180.

    .venv/bin/python -I scripts/catalog/build_depth_grid.py /path/to/etopo_0p1.nc
"""
import sys
from pathlib import Path

import numpy as np
from scipy.io import netcdf_file

OUT = Path(__file__).resolve().parents[2] / "data" / "places" / "etopo_0p1.npz"

with netcdf_file(sys.argv[1], "r", mmap=False) as nc:
    lat = np.array(nc.variables["latitude"][:], dtype=np.float64)
    lon = np.array(nc.variables["longitude"][:], dtype=np.float64)
    z = np.array(nc.variables["z"][:], dtype=np.float32)
z[(z < -12000) | ~np.isfinite(z)] = 0
z = np.clip(z, -2000, 50)  # surge needs shelf depths; land only needs "is land". Keeps the file small.
lon = ((lon + 180) % 360) - 180
order = np.argsort(lon)
lon, z = lon[order], z[:, order]
if lat[0] > lat[-1]:
    lat, z = lat[::-1], z[::-1]
print("grid", z.shape, "lat", lat[0], lat[-1], "lon", lon[0], lon[-1], "z", z.min(), z.max())
OUT.parent.mkdir(parents=True, exist_ok=True)
np.savez_compressed(OUT, z=np.round(z).astype(np.int16), lat0=lat[0], lon0=lon[0], step=float(np.median(np.diff(lat))))
print(OUT, OUT.stat().st_size // 1024, "KB")
