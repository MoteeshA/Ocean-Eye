"""Build a separate, queryable historical catalog from NOAA/NCEI IBTrACS CSV.

The validated CycloraAI research dataset is never read or modified here.
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCE_URL = "https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/ibtracs.since1980.list.v04r01.csv"
REQUIRED = {"SID", "SEASON", "BASIN", "SUBBASIN", "NAME", "ISO_TIME", "NATURE", "LAT", "LON", "WMO_WIND", "WMO_PRES", "WMO_AGENCY", "TRACK_TYPE"}
AVERAGING = {
    "hurdat_atl": "1-minute", "hurdat_epa": "1-minute", "atcf": "1-minute",
    "tokyo": "10-minute", "newdelhi": "3-minute", "reunion": "10-minute",
    "bom": "10-minute", "nadi": "10-minute", "wellington": "10-minute",
}


def nullable_number(value: str) -> float | None:
    value = value.strip()
    if not value:
        return None
    number = float(value)
    if not (-9998 < number < 9998):
        return None
    return number


def build(source: Path, destination: Path) -> dict:
    if not source.is_file():
        raise FileNotFoundError(f"Missing official IBTrACS source: {source}\nDownload: {SOURCE_URL}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    con = sqlite3.connect(temporary)
    counts: collections.Counter[str] = collections.Counter()
    try:
        con.executescript("""
            PRAGMA journal_mode=OFF;
            PRAGMA synchronous=OFF;
            CREATE TABLE storms (
                sid TEXT PRIMARY KEY, name TEXT, season INTEGER NOT NULL, basin TEXT NOT NULL,
                basins TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL,
                peak_wind_kt REAL, minimum_pressure_hpa REAL, point_count INTEGER NOT NULL,
                domain TEXT NOT NULL DEFAULT 'catalog_historical'
            );
            CREATE TABLE track_points (
                sid TEXT NOT NULL, timestamp TEXT NOT NULL, latitude REAL NOT NULL,
                longitude REAL NOT NULL, basin TEXT NOT NULL, subbasin TEXT,
                nature TEXT, wind_kt REAL, pressure_hpa REAL, reporting_agency TEXT,
                wind_averaging_period TEXT, PRIMARY KEY (sid, timestamp)
            ) WITHOUT ROWID;
        """)
        with source.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            missing = REQUIRED.difference(reader.fieldnames or [])
            if missing:
                raise ValueError(f"Incompatible IBTrACS CSV: missing {sorted(missing)}")
            next(reader, None)  # units row, not a storm observation
            batch = []
            for row in reader:
                counts["rows_seen"] += 1
                if row["TRACK_TYPE"].strip().lower() != "main":
                    counts["non_main_rows_excluded"] += 1
                    continue
                try:
                    sid = row["SID"].strip()
                    season = int(row["SEASON"].strip())
                    basin = row["BASIN"].strip().upper()
                    stamp = row["ISO_TIME"].strip().replace(" ", "T") + "Z"
                    lat = float(row["LAT"])
                    lon = float(row["LON"])
                    if not sid or not basin or not (-90 <= lat <= 90 and -180 <= lon <= 360) or len(stamp) != 20:
                        raise ValueError("missing identity or invalid coordinates/time")
                except (TypeError, ValueError):
                    counts["malformed_rows_skipped"] += 1
                    continue
                agency = row["WMO_AGENCY"].strip().lower() or None
                wind = nullable_number(row["WMO_WIND"])
                pressure = nullable_number(row["WMO_PRES"])
                if wind is None:
                    counts["missing_wind_points"] += 1
                if pressure is None:
                    counts["missing_pressure_points"] += 1
                name = row["NAME"].strip()
                if not name or name.upper() in {"UNNAMED", "NOT_NAMED"}:
                    name = None
                nature = row["NATURE"].strip().upper() or None
                if nature == "NR":
                    nature = None
                batch.append((sid, stamp, lat, lon, basin, row["SUBBASIN"].strip() or None,
                              nature, wind, pressure, agency, AVERAGING.get(agency)))
                if len(batch) >= 5000:
                    con.executemany("INSERT OR IGNORE INTO track_points VALUES (?,?,?,?,?,?,?,?,?,?,?)", batch)
                    batch.clear()
                counts["valid_main_rows"] += 1
            if batch:
                con.executemany("INSERT OR IGNORE INTO track_points VALUES (?,?,?,?,?,?,?,?,?,?,?)", batch)
        # Keep one source-derived identity per SID. The first valid point defines primary basin.
        # Name and season come from the source's own SID grouping, never from model data.
        with source.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            next(reader, None)
            identities = {}
            for row in reader:
                if row["TRACK_TYPE"].strip().lower() != "main":
                    continue
                sid = row["SID"].strip()
                if not sid:
                    continue
                try:
                    season = int(row["SEASON"].strip())
                except ValueError:
                    continue
                name = row["NAME"].strip()
                name = None if not name or name.upper() in {"UNNAMED", "NOT_NAMED"} else name
                if sid not in identities:
                    identities[sid] = (name, season)
                elif identities[sid][0] is None and name is not None:
                    identities[sid] = (name, identities[sid][1])
        cursor = con.execute("SELECT sid, MIN(timestamp), MAX(timestamp), COUNT(*), MAX(wind_kt), MIN(pressure_hpa) FROM track_points GROUP BY sid")
        storms = []
        for sid, start, end, point_count, peak, minimum in cursor:
            name, season = identities[sid]
            basins = [r[0] for r in con.execute("SELECT basin FROM track_points WHERE sid=? GROUP BY basin ORDER BY MIN(timestamp)", (sid,))]
            storms.append((sid, name, season, basins[0], json.dumps(basins), start, end, peak, minimum, point_count, "catalog_historical"))
            counts[f"basin_{basins[0]}"] += 1
            if name is None:
                counts["unnamed_storms"] += 1
        con.executemany("INSERT INTO storms VALUES (?,?,?,?,?,?,?,?,?,?,?)", storms)
        con.executescript("""
            CREATE INDEX storms_season ON storms(season);
            CREATE INDEX storms_basin ON storms(basin);
            CREATE INDEX storms_name ON storms(name COLLATE NOCASE);
            CREATE INDEX storms_start ON storms(start_time);
            CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        con.executemany("INSERT INTO metadata VALUES (?,?)", [
            ("dataset", "NOAA/NCEI IBTrACS"), ("version", "v04r01"),
            ("subset", "since1980; main tracks only"), ("source_url", SOURCE_URL),
        ])
        con.commit()
        con.execute("VACUUM")
        counts["storms"] = len(storms)
        counts["observations"] = con.execute("SELECT COUNT(*) FROM track_points").fetchone()[0]
        counts["first_season"] = con.execute("SELECT MIN(season) FROM storms").fetchone()[0]
        counts["last_season"] = con.execute("SELECT MAX(season) FROM storms").fetchone()[0]
    except Exception:
        con.close()
        temporary.unlink(missing_ok=True)
        raise
    con.close()
    temporary.replace(destination)
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "data/raw/catalog/ibtracs.since1980.list.v04r01.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "data/catalog/ibtracs_v04r01.sqlite")
    args = parser.parse_args()
    report = build(args.source, args.output)
    report_path = args.output.with_suffix(".ingest.json")
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))
