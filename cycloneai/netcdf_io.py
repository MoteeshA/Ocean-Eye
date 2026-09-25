"""Serialize NetCDF4/HDF5 reads inside the threaded API process.

The netCDF4/HDF5 C libraries used by xarray builds are not consistently
thread-safe. Keep each dataset open/read/close operation under one process-wide
reentrant lock; this affects I/O scheduling only, not the data or calculations.
"""
from threading import RLock

NETCDF_LOCK = RLock()
