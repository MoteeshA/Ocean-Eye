"""Read-only API access to the independent IBTrACS historical catalog."""
from __future__ import annotations

import gzip
import json
import shutil
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

from fastapi import HTTPException


SOURCE_URL = "https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/ibtracs.since1980.list.v04r01.csv"
BASINS = {"NA": "North Atlantic", "EP": "Eastern/Central Pacific", "WP": "Western Pacific",
          "NI": "North Indian Ocean", "SI": "South Indian Ocean", "SP": "South Pacific",
          "SA": "South Atlantic"}
_extract_lock = threading.Lock()


def catalog_path(root: Path) -> Path:
    path = root / "data/catalog/ibtracs_v04r01.sqlite"
    if path.is_file():
        return path
    archive = path.with_suffix(".sqlite.gz")
    if not archive.is_file():
        raise HTTPException(status_code=503, detail="Historical catalog is not installed. Run the documented IBTrACS ingestion step.")
    with _extract_lock:
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".extracting")
            try:
                with gzip.open(archive, "rb") as source, temporary.open("wb") as target:
                    shutil.copyfileobj(source, target)
                with closing(sqlite3.connect(temporary)) as con:
                    if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise ValueError("Catalog archive failed SQLite integrity check")
                temporary.replace(path)
            except Exception as exc:
                temporary.unlink(missing_ok=True)
                raise HTTPException(status_code=503, detail=f"Historical catalog archive is invalid: {exc}") from exc
    return path


def connect(root: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{catalog_path(root)}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def summary(row: sqlite3.Row) -> dict:
    return {
        "id": row["sid"], "name": row["name"], "season": row["season"],
        "basin": row["basin"], "basinName": BASINS.get(row["basin"], row["basin"]),
        "basins": json.loads(row["basins"]), "startTime": row["start_time"],
        "endTime": row["end_time"], "peakWindKt": row["peak_wind_kt"],
        "minimumPressureHpa": row["minimum_pressure_hpa"],
        "pointCount": row["point_count"], "domain": "catalog_historical",
        "source": {"provider": "NOAA/NCEI", "dataset": "IBTrACS", "version": "v04r01", "url": SOURCE_URL},
    }


def list_storms(root: Path, q: str = "", season: int | None = None, basin: str = "", page: int = 1, page_size: int = 25) -> dict:
    if page < 1 or not 1 <= page_size <= 100:
        raise HTTPException(status_code=422, detail="page must be positive and page_size must be 1–100")
    clauses, args = [], []
    query = q.strip()
    if query:
        if query.isdecimal() and len(query) == 4 and season is None:
            clauses.append("season=?")
            args.append(int(query))
        else:
            clauses.append("name LIKE ? COLLATE NOCASE")
            args.append("%" + query + "%")
    if season is not None:
        clauses.append("season=?")
        args.append(season)
    if basin:
        basin = basin.upper()
        if basin not in BASINS:
            raise HTTPException(status_code=422, detail="Unknown IBTrACS basin")
        clauses.append("basin=?")
        args.append(basin)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with closing(connect(root)) as con:
        total = con.execute("SELECT COUNT(*) FROM storms" + where, args).fetchone()[0]
        rows = con.execute("SELECT * FROM storms" + where + " ORDER BY season DESC, start_time DESC, sid LIMIT ? OFFSET ?", args + [page_size, (page - 1) * page_size]).fetchall()
    return {"items": [summary(row) for row in rows], "page": page, "pageSize": page_size, "total": total,
            "domain": "catalog_historical", "scope": "Archived main tracks since 1980; not live monitoring or research forecast validation"}


def storm_detail(root: Path, sid: str) -> dict:
    with closing(connect(root)) as con:
        row = con.execute("SELECT * FROM storms WHERE sid=?", (sid,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Catalog storm not found")
        points = con.execute("SELECT * FROM track_points WHERE sid=? ORDER BY timestamp", (sid,)).fetchall()
    return {**summary(row), "track": [{
        "timestamp": point["timestamp"], "latitude": point["latitude"], "longitude": point["longitude"],
        "basin": point["basin"], "subbasin": point["subbasin"], "nature": point["nature"],
        "windKt": point["wind_kt"], "pressureHpa": point["pressure_hpa"],
        "reportingAgency": point["reporting_agency"],
        "windAveragingPeriod": point["wind_averaging_period"],
    } for point in points]}


def catalog_meta(root: Path) -> dict:
    with closing(connect(root)) as con:
        rows = con.execute("SELECT basin, COUNT(*) AS count FROM storms GROUP BY basin ORDER BY count DESC").fetchall()
        total = con.execute("SELECT COUNT(*) FROM storms").fetchone()[0]
        first, last = con.execute("SELECT MIN(season), MAX(season) FROM storms").fetchone()
    return {"total": total, "firstSeason": first, "lastSeason": last,
            "basins": [{"code": row["basin"], "name": BASINS.get(row["basin"], row["basin"]), "count": row["count"]} for row in rows],
            "domain": "catalog_historical", "sourceUrl": SOURCE_URL, "version": "v04r01"}
