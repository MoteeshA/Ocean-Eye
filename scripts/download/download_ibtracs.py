#!/usr/bin/env python3
"""Download the official NOAA/NCEI North Indian Ocean IBTrACS CSV."""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path
import sys

import requests
import yaml
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
LOG = logging.getLogger("download_ibtracs")


def main() -> int:
    config = yaml.safe_load((ROOT / "configs/project.yaml").read_text())["ibtracs"]
    destination = ROOT / config["raw_path"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size:
        try:
            header = pd.read_csv(destination, nrows=0)
            if {"SID", "ISO_TIME", "BASIN"}.issubset(header.columns):
                digest = hashlib.sha256(destination.read_bytes()).hexdigest()
                LOG.info("Existing IBTrACS CSV passed header integrity check; preserving it: %s (sha256=%s)", destination, digest)
                return 0
            LOG.warning("Existing file lacks expected IBTrACS columns; replacing via verified temporary download")
        except Exception as exc:
            LOG.warning("Existing file failed CSV integrity check (%s); replacing via temporary download", exc)

    LOG.info("Downloading official North Indian IBTrACS from %s", config["url"])
    try:
        response = requests.get(config["url"], timeout=(20, 180), stream=True)
        response.raise_for_status()
        temp = destination.with_suffix(destination.suffix + ".part")
        hasher = hashlib.sha256()
        size = 0
        with temp.open("wb") as output:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    output.write(chunk)
                    hasher.update(chunk)
                    size += len(chunk)
        if size == 0:
            temp.unlink(missing_ok=True)
            raise RuntimeError("Downloaded response was empty")
        temp.replace(destination)
        LOG.info("Saved %s bytes to %s", size, destination)
        LOG.info("sha256=%s", hasher.hexdigest())
    except Exception as exc:
        LOG.exception("IBTrACS download failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
