"""Isolated experimental near-real-time providers.

Nothing in this module reads or writes the historical scientific dataset.
Provider errors are represented as status/data responses instead of bubbling
into the historical replay API.
"""
from __future__ import annotations

import base64
import json
import functools
import re
import hashlib
import math
import os
import time
import zlib
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
import xml.etree.ElementTree as ET

import numpy as np
import requests
import xarray as xr
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from cycloneai.netcdf_io import NETCDF_LOCK
from cycloneai.api.imd import IMDPublicBulletinProvider

NIO_BBOX = (-20.0, -15.0, 125.0, 40.0)  # west, south, east, north
GIBS_BASE = "https://gibs.earthdata.nasa.gov"
# Suomi-NPP VIIRS stopped updating on 2026-11-02; NOAA-20 is the current
# polar-orbiter true-colour product.
GIBS_LAYER = "VIIRS_NOAA20_CorrectedReflectance_TrueColor_v2.1_NRT"
# Daily true-colour composites, newest product wins. GIBS retires layer
# versions (NOAA-20 v2 stopped at 2021-12-31, SNPP at 2026-11-02), so the
# layer is chosen from the capabilities document instead of being pinned.
GIBS_TRUECOLOR = re.compile(r"^(VIIRS|MODIS)_(\w+?)_CorrectedReflectance_TrueColor_v[\d.]+_NRT$")
GIBS_PREFERENCE = ("VIIRS_NOAA20", "VIIRS_NOAA21", "VIIRS_SNPP", "MODIS_Aqua", "MODIS_Terra")


def pick_gibs_truecolor(root: "ET.Element") -> tuple[str, str]:
    """Return (layer name, product date) of the most recent daily true-colour layer."""
    best: tuple[str, int, str] | None = None
    for node in root.iter("Layer"):
        name = node.findtext("Name") or ""
        match = GIBS_TRUECOLOR.match(name)
        if not match:
            continue
        ext = next((child for child in node if child.tag.endswith("Extent") and child.attrib.get("name") == "time"), None)
        if ext is None:
            continue
        date = ext.attrib.get("default") or ((ext.text or "").split(",")[-1].split("/")[1:2] or [""])[0]
        if not date:
            continue
        family = f"{match.group(1)}_{match.group(2)}"
        rank = GIBS_PREFERENCE.index(family) if family in GIBS_PREFERENCE else len(GIBS_PREFERENCE)
        if best is None or (date[:10], -rank) > (best[2][:10], -best[1]):
            best = (name, rank, date)
    if best is None:
        raise RuntimeError("GIBS lists no daily true-colour layer")
    return best[0], best[2][:10]


def image_coverage(png: bytes) -> float:
    """Fraction of pixels that carry imagery (not transparent and not pure black)."""
    try:
        from io import BytesIO
        import numpy as np
        from PIL import Image
        pixels = np.asarray(Image.open(BytesIO(png)).convert("RGBA"))
    except Exception:
        return 1.0
    filled = (pixels[..., 3] > 0) & (pixels[..., :3].max(axis=2) > 12)
    return float(filled.mean())


def gibs_provider_label(layer: str) -> str:
    match = GIBS_TRUECOLOR.match(layer)
    if not match:
        return "NASA GIBS"
    sensor, platform = match.group(1), match.group(2).replace("NOAA", "NOAA-").replace("SNPP", "Suomi NPP")
    return f"NASA GIBS / {sensor} {platform}"
GIBS_CAPS = f"{GIBS_BASE}/wms/epsg4326/nrt/wms.cgi?SERVICE=WMS&REQUEST=GetCapabilities&VERSION=1.1.1"
GIBS_MAP = f"{GIBS_BASE}/wms/epsg4326/nrt/wms.cgi"
OISST_BASE = "https://www.ncei.noaa.gov/data/sea-surface-temperature-optimum-interpolation/v2.1/access/avhrr"
GFS_BASE = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"
GFS_BBOX = (35.0, 0.0, 125.0, 35.0)  # western/southern/eastern/northern limits, degrees


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _json_array(a: np.ndarray) -> dict[str, Any]:
    arr = np.asarray(a, dtype="<f4")
    mask = np.isfinite(arr)
    return {"shape": list(arr.shape), "dtype": "float32-le", "encoding": "zlib+base64",
            "values": base64.b64encode(zlib.compress(np.where(mask, arr, 0).tobytes(), 6)).decode(),
            "mask_encoding": "packbits-little+base64",
            "valid_mask": base64.b64encode(np.packbits(mask.ravel(), bitorder="little").tobytes()).decode()}


def _http() -> requests.Session:
    session=requests.Session()
    session.mount("https://",HTTPAdapter(max_retries=Retry(total=2,connect=2,read=2,backoff_factor=0.25,status_forcelist=(429,500,502,503,504),allowed_methods=("GET",))))
    return session


def _prune(cache_dir:Path,pattern:str,max_age_days:int)->None:
    cutoff=time.time()-max_age_days*86400
    for path in cache_dir.glob(pattern):
        try:
            if path.stat().st_mtime<cutoff:path.unlink()
        except OSError:pass


def _mosdac_credentials_available(cache_dir: Path) -> bool:
    """Read optional MOSDAC secrets from process env or the ignored project .env.

    Credential values are used only as a presence check here and are never
    returned from the NRT API or written to provider metadata.
    """
    values = _mosdac_settings(cache_dir)
    return bool(values.get("MOSDAC_USERNAME") and values.get("MOSDAC_PASSWORD"))


def _mosdac_settings(cache_dir: Path) -> dict[str, str]:
    values = {key: os.environ.get(key, "") for key in ("MOSDAC_USERNAME", "MOSDAC_PASSWORD", "MOSDAC_DATASET_ID")}
    values["MOSDAC_DATASET_ID"] = values["MOSDAC_DATASET_ID"] or "3SIMG_L1B_STD"
    env_path = cache_dir.parent.parent / ".env"
    if env_path.is_file():
        try:
            for line in env_path.read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                if key in values and not values[key]:
                    values[key] = value.strip().strip("\"'")
        except OSError:
            pass
    return values


class MosdacProvider:
    """Approved-account MOSDAC download path; IR is withheld until HDF checks pass."""
    name = "mosdac_insat3ds"
    SEARCH_URL = "https://mosdac.gov.in/apios/datasets.json"
    TOKEN_URL = "https://mosdac.gov.in/download_api/gettoken"
    DOWNLOAD_URL = "https://mosdac.gov.in/download_api/download"

    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir / "mosdac_insat3ds"

    def _render_ir(self, decoded: dict[str,Any], bbox: tuple[float,float,float,float], identity: str = "latest") -> str:
        import matplotlib
        matplotlib.use("Agg", force=True)
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        west,south,east,north=(round(float(v),3) for v in bbox)
        key=hashlib.sha1(("scatter-v6,"+identity+","+",".join(map(str,(west,south,east,north)))).encode()).hexdigest()[:12]
        path=self.cache_dir/f"insat3ds_ir_{key}.png"
        if path.exists(): return key
        def unpack(item:dict[str,Any])->tuple[np.ndarray,np.ndarray]:
            shape=tuple(item["shape"])
            values=np.frombuffer(zlib.decompress(base64.b64decode(item["values"])),dtype="<f4").reshape(shape)
            bits=np.frombuffer(base64.b64decode(item["valid_mask"]),dtype=np.uint8)
            valid=np.unpackbits(bits,bitorder="little")[:values.size].reshape(shape).astype(bool)
            return values,valid
        values,valid=unpack(decoded["data"]);lat,lat_valid=unpack(decoded["latitude"]);lon,lon_valid=unpack(decoded["longitude"])
        valid &= lat_valid & lon_valid
        indices=np.flatnonzero(valid.ravel())
        stride=max(1,int(np.ceil(indices.size/650_000)))
        indices=indices[::stride]
        flat_values=values.ravel();flat_lat=lat.ravel();flat_lon=lon.ravel()
        fig=Figure(figsize=(12,8),dpi=100,facecolor=(0,0,0,0));FigureCanvasAgg(fig)
        ax=fig.add_axes((0,0,1,1));ax.set_facecolor((0,0,0,0))
        # Use the full source LUT range: clipping at 305 K loses warm-scene
        # contrast and is inconsistent with the calibrated TIR1 product.
        from matplotlib.colors import LinearSegmentedColormap
        # Cold cloud tops use cyan/navy; warmer brightness temperatures fade to peach.
        ir_cmap=LinearSegmentedColormap.from_list("insat_tir1_warm_ir",[(0.00,"#092b43"),(0.12,"#105b79"),(0.25,"#11869a"),(0.36,"#3caaa0"),(0.48,"#9eae7c"),(0.58,"#dfb36c"),(0.68,"#d97852"),(0.79,"#d88d72"),(0.90,"#e4bda4"),(1.00,"#f3e6d8")])
        rgba=ir_cmap(np.clip((flat_values[indices]-180.0)/160.0,0.0,1.0))
        edge_width=max(0.001,min(east-west,north-south)*0.12)
        edge_distance=np.minimum.reduce((flat_lon[indices]-west,east-flat_lon[indices],flat_lat[indices]-south,north-flat_lat[indices]))
        fade=np.clip(edge_distance/edge_width,0.0,1.0)
        # Feather the raster boundary so the focused IR scene blends into the basemap.
        rgba[:,3]=fade*0.96
        ax.scatter(flat_lon[indices],flat_lat[indices],color=rgba,s=3.5,marker="s",linewidths=0,rasterized=True)
        ax.set_xlim(west,east);ax.set_ylim(south,north);ax.set_axis_off()
        fig.savefig(path,dpi=100,transparent=True,pad_inches=0)
        return key

    def rendered_image(self,key:str)->Path:
        if not re.fullmatch(r"[a-f0-9]{12}",key): raise ValueError("Invalid INSAT image cache key")
        path=self.cache_dir/f"insat3ds_ir_{key}.png"
        if not path.is_file(): raise FileNotFoundError("No rendered INSAT scene is cached for this view")
        return path

    def cached_latest_ir(self, bbox: tuple[float,float,float,float] = NIO_BBOX) -> dict[str, Any] | None:
        """Return the last verified product after a failed refresh, explicitly marked cached."""
        meta_path=self.cache_dir/"insat3ds_latest.json"
        try:
            meta=json.loads(meta_path.read_text());granule=self.cache_dir/meta["cache_file"]
            if not granule.is_file(): return None
            decoded=self.decode_ir(granule,bbox);key=self._render_ir(decoded,bbox,meta.get("cache_file","cached-latest"))
            source_time=meta.get("observation_time") or meta.get("source_time")
            try:
                observed=datetime.fromisoformat(str(source_time).replace("Z","+00:00"))
                age_seconds=max(0,int((utc_now()-observed).total_seconds()))
            except (TypeError,ValueError): age_seconds=None
            return {**meta,**decoded,"source_time":source_time,"observation_time":source_time,
                    "retrieval_time":meta.get("retrieval_time"),"coverage":{"west":bbox[0],"south":bbox[1],"east":bbox[2],"north":bbox[3]},
                    "image_key":key,"image_url":f"/api/nrt/insat/image?key={key}",
                    "cache_status":"CACHED — LAST VERIFIED INSAT PRODUCT",
                    "validation_status":"CACHED PRODUCT / LUT + GEOLOCATION CHECKS PASSED",
                    "age_seconds":age_seconds,
                    "note":"Refresh failed; displaying the last verified INSAT-3DS TIR1 brightness-temperature observation. Use the source timestamp and age to assess freshness; colours are not cloud-top height."}
        except (OSError,ValueError,KeyError):
            return None

    def cached_latest_ir_image(self, bbox: tuple[float,float,float,float] = NIO_BBOX) -> dict[str, Any] | None:
        """Return an already-rendered cached INSAT image without decoding the HDF granule."""
        meta_path=self.cache_dir/"insat3ds_latest.json"
        try:
            meta=json.loads(meta_path.read_text())
            granule=self.cache_dir/meta["cache_file"]
            if not granule.is_file(): return None
            west,south,east,north=(round(float(v),3) for v in bbox)
            identity=meta.get("cache_file","cached-latest")
            key=hashlib.sha1(("scatter-v6,"+identity+","+",".join(map(str,(west,south,east,north)))).encode()).hexdigest()[:12]
            if not self.rendered_image(key).is_file(): return None
            source_time=meta.get("observation_time") or meta.get("source_time")
            try:
                observed=datetime.fromisoformat(str(source_time).replace("Z","+00:00"))
                age_seconds=max(0,int((utc_now()-observed).total_seconds()))
            except (TypeError,ValueError): age_seconds=None
            return {**meta,"source_time":source_time,"observation_time":source_time,
                    "coverage":{"west":west,"south":south,"east":east,"north":north},
                    "image_key":key,"image_url":f"/api/nrt/insat/image?key={key}",
                    "cache_status":"CACHED — LAST VERIFIED INSAT PRODUCT",
                    "validation_status":"CACHED PRODUCT / LUT + GEOLOCATION CHECKS PASSED",
                    "age_seconds":age_seconds,
                    "note":"Showing the last verified INSAT-3DS TIR1 observation while checking for a newer granule. Use the source timestamp and age to assess freshness."}
        except (OSError,ValueError,KeyError):
            return None

    @staticmethod
    def _datasets(path: Path) -> dict[str, Any]:
        """Index HDF datasets by leaf name without assuming HDF group placement."""
        import h5py
        found: dict[str, Any] = {}
        with h5py.File(path, "r") as hdf:
            def collect(name, obj):
                if isinstance(obj, h5py.Dataset): found.setdefault(name.rsplit("/", 1)[-1], obj[()])
            hdf.visititems(collect)
            attrs = {key: value for key, value in hdf.attrs.items()}
        found["__attrs__"] = attrs
        return found

    @staticmethod
    def decode_ir(path: Path, bbox: tuple[float, float, float, float] = NIO_BBOX) -> dict[str, Any]:
        """Decode TIR1 counts using the product BT LUT and native per-pixel lat/lon."""
        import h5py
        with h5py.File(path, "r") as hdf:
            items: dict[str, h5py.Dataset] = {}
            def collect(name, obj):
                if isinstance(obj, h5py.Dataset): items.setdefault(name.rsplit("/", 1)[-1], obj)
            hdf.visititems(collect)
            required = ("IMG_TIR1", "IMG_TIR1_TEMP", "Latitude", "Longitude")
            missing = [key for key in required if key not in items]
            if missing:
                raise ValueError("INSAT HDF5 is missing required datasets: " + ", ".join(missing))
            channel = items["IMG_TIR1"]
            counts = np.asarray(channel[...]).squeeze()
            lat_ds, lon_ds, lut_ds = items["Latitude"], items["Longitude"], items["IMG_TIR1_TEMP"]
            lat_raw, lon_raw = np.asarray(lat_ds[...]).squeeze(), np.asarray(lon_ds[...]).squeeze()
            lut = np.asarray(lut_ds[...]).squeeze().astype(np.float32)
            if counts.ndim != 2 or lat_raw.shape != counts.shape or lon_raw.shape != counts.shape:
                raise ValueError("INSAT TIR1 and native geolocation dimensions do not match")
            if lut.ndim != 1 or lut.size < 1024:
                raise ValueError("INSAT TIR1 temperature lookup table has unexpected dimensions")
            def scaled(dataset: h5py.Dataset, raw: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
                fill = dataset.attrs.get("_FillValue", dataset.attrs.get("missing_value"))
                valid = np.isfinite(raw)
                if fill is not None:
                    valid &= raw != fill
                scale = float(dataset.attrs.get("scale_factor", 1.0))
                offset = float(dataset.attrs.get("add_offset", 0.0))
                return raw.astype(np.float32) * scale + offset, valid
            lat, lat_valid = scaled(lat_ds, lat_raw)
            lon, lon_valid = scaled(lon_ds, lon_raw)
            count_valid = np.isfinite(counts)
            fill = channel.attrs.get("_FillValue", channel.attrs.get("missing_value"))
            if fill is not None:
                count_valid &= counts != fill
            invert = channel.attrs.get("invert", False)
            if isinstance(invert, bytes):
                invert = invert.decode("ascii", "ignore")
            if str(invert).lower() in ("true", "1"):
                counts = 1023 - counts
            index = np.clip(np.rint(np.where(count_valid, counts, 0)).astype(np.int64), 0, lut.size - 1)
            bt = lut[index]
            units = lut_ds.attrs.get("units", "K")
            if isinstance(units, bytes): units = units.decode("ascii", "ignore")
            if str(units).strip().lower() not in ("k", "kelvin", "degrees_k", "degree_k"):
                raise ValueError("INSAT TIR1 temperature LUT units are not identified as kelvin")
            valid = count_valid & lat_valid & lon_valid & np.isfinite(bt) & (bt >= 150.0) & (bt <= 350.0)
            valid &= (lat >= bbox[1]) & (lat <= bbox[3]) & (lon >= bbox[0]) & (lon <= bbox[2])
            rows, cols = np.where(valid)
            if not len(rows):
                raise ValueError("INSAT product has no valid TIR1 pixels inside the requested region")
            y0,y1=max(0,int(rows.min())-1),min(counts.shape[0],int(rows.max())+2)
            x0,x1=max(0,int(cols.min())-1),min(counts.shape[1],int(cols.max())+2)
            crop_valid = valid[y0:y1,x0:x1]
            vals = np.where(crop_valid, bt[y0:y1,x0:x1], np.nan).astype(np.float32)
            crop_lat = np.where(crop_valid, lat[y0:y1,x0:x1], np.nan).astype(np.float32)
            crop_lon = np.where(crop_valid, lon[y0:y1,x0:x1], np.nan).astype(np.float32)
            lut_range = [float(np.nanmin(lut)), float(np.nanmax(lut))]
            attrs = {key: (value.decode("utf-8", "ignore") if isinstance(value, bytes) else str(value)) for key,value in hdf.attrs.items()}
        if not np.isfinite(vals).any() or not (150 <= float(np.nanmin(vals)) <= float(np.nanmax(vals)) <= 350):
            raise ValueError("INSAT TIR1 brightness temperature failed physical range checks")
        return {"data":_json_array(vals),"latitude":_json_array(crop_lat),"longitude":_json_array(crop_lon),
                "valid_pixels":int(np.isfinite(vals).sum()),"shape":list(vals.shape),
                "brightness_temperature_range_kelvin":[float(np.nanmin(vals)),float(np.nanmax(vals))],
                "lut_range_kelvin":lut_range,"product_attributes":attrs,
                "processing_performed":"INSAT TIR1 gray counts mapped through the product IMG_TIR1_TEMP LUT; channel inversion, fill values, native per-pixel geolocation and NIO bounds applied; no resampling"}

    def latest_ir(self, force: bool = False, bbox: tuple[float,float,float,float] = NIO_BBOX,
                  observation_time: str | None = None) -> dict[str, Any]:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        settings = _mosdac_settings(self.cache_dir.parent)
        username,password = settings.get("MOSDAC_USERNAME"),settings.get("MOSDAC_PASSWORD")
        if not username or not password:
            raise RuntimeError("MOSDAC account configuration required; use the ignored project .env")
        target_time = None
        if observation_time:
            try:
                target_time = datetime.fromisoformat(observation_time.replace("Z", "+00:00"))
                if target_time.tzinfo is None: target_time = target_time.replace(tzinfo=timezone.utc)
                target_time = target_time.astimezone(timezone.utc)
            except ValueError as exc:
                raise ValueError("observation_time must be an ISO 8601 timestamp") from exc
        meta_path = (self.cache_dir / f"insat3ds_at_{target_time.strftime('%Y%m%dT%H%M')}.json"
                     if target_time else self.cache_dir / "insat3ds_latest.json")
        if target_time and not force and meta_path.exists():
            try:
                meta=json.loads(meta_path.read_text());granule=self.cache_dir/meta["cache_file"]
                if granule.is_file():
                    west,south,east,north=(round(float(v),3) for v in bbox)
                    identity=meta.get("cache_file", "archived-insat")
                    key=hashlib.sha1(("scatter-v6,"+identity+","+",".join(map(str,(west,south,east,north)))).encode()).hexdigest()[:12]
                    try: image_path=self.rendered_image(key)
                    except FileNotFoundError: image_path=None
                    if image_path is None:
                        decoded=self.decode_ir(granule,bbox);key=self._render_ir(decoded,bbox,identity)
                    return {**meta,"source_time":meta.get("observation_time"),"observation_time":meta.get("observation_time"),
                            "coverage":{"west":west,"south":south,"east":east,"north":north},
                            "image_key":key,"image_url":f"/api/nrt/insat/image?key={key}",
                            "cache_status":"CACHED VERIFIED ARCHIVE GRANULE",
                            "validation_status":"CACHED PRODUCT / LUT + GEOLOCATION CHECKS PASSED"}
            except (OSError,ValueError,KeyError):
                pass
        if not force and not target_time and meta_path.exists():
            try:
                meta=json.loads(meta_path.read_text())
                granule=self.cache_dir/meta["cache_file"]
                if granule.is_file() and time.time()-granule.stat().st_mtime<900:
                    meta={k:v for k,v in meta.items() if k not in ("data","latitude","longitude","product_attributes","processing_performed","valid_pixels","shape","brightness_temperature_range_kelvin","lut_range_kelvin")}
                    meta_path.write_text(json.dumps(meta))
                    decoded=self.decode_ir(granule,bbox)
                    key=self._render_ir(decoded,bbox,meta.get("cache_file","latest"))
                    source_time=meta.get("observation_time") or meta.get("source_time")
                    match=re.search(r"_(\d{2}[A-Z]{3}\d{4}_\d{4})_",meta["cache_file"])
                    if match:
                        try: source_time=iso(datetime.strptime(match.group(1),"%d%b%Y_%H%M").replace(tzinfo=timezone.utc))
                        except ValueError: pass
                    return {**meta,**decoded,"source_time":source_time,"observation_time":source_time,"coverage":{"west":bbox[0],"south":bbox[1],"east":bbox[2],"north":bbox[3]},"image_key":key,"image_url":f"/api/nrt/insat/image?key={key}","cache_status":"CACHED"}
            except (OSError,ValueError,KeyError):
                pass
        now=utc_now()
        search_time=target_time or now
        start=(search_time-timedelta(days=1 if target_time else 2)).date().isoformat()
        end=(search_time+timedelta(days=1) if target_time else now).date().isoformat()
        dataset_id=settings.get("MOSDAC_DATASET_ID") or "3SIMG_L1B_STD"
        session=_http()
        params={"datasetId":dataset_id,"startTime":start,"endTime":end,"count":"100" if target_time else "10",
                "boundingBox":f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}"}
        search=session.get(self.SEARCH_URL,params=params,timeout=(8,25));
        if search.status_code!=200:
            raise RuntimeError(f"MOSDAC catalogue search failed (HTTP {search.status_code})")
        try: entries=search.json().get("entries",[])
        except (ValueError,AttributeError) as exc: raise RuntimeError("MOSDAC catalogue returned invalid JSON") from exc
        if not entries: raise RuntimeError(f"MOSDAC catalogue has no {dataset_id} granules for the recent date range")
        def entry_time(row: dict[str, Any]) -> datetime | None:
            match=re.search(r"_(\d{2}[A-Z]{3}\d{4}_\d{4})_",Path(str(row.get("identifier") or "")).name)
            if not match: return None
            try: return datetime.strptime(match.group(1),"%d%b%Y_%H%M").replace(tzinfo=timezone.utc)
            except ValueError: return None
        if target_time:
            timed=[row for row in entries if entry_time(row) is not None]
            if not timed: raise RuntimeError("MOSDAC catalogue returned no timestamped INSAT granules for this date")
            entry=min(timed,key=lambda row:abs((entry_time(row)-target_time).total_seconds()))
            offset=abs((entry_time(entry)-target_time).total_seconds())
            if offset>30*60: raise RuntimeError("No INSAT-3DS TIR1 granule is available within 30 minutes of the cyclone fix")
        else:
            entry=max(entries,key=lambda row:str(row.get("updated") or ""))
        record_id=entry.get("id"); identifier=Path(str(entry.get("identifier") or "")).name
        if not record_id or not identifier or identifier in (".",".."):
            raise RuntimeError("MOSDAC catalogue entry is missing an id or safe product filename")
        file_path=self.cache_dir/identifier
        if file_path.is_file():
            # A newer catalogue check may still point to the already verified
            # granule. Reuse it instead of downloading the same ~500 MB file.
            decoded=self.decode_ir(file_path,bbox);key=self._render_ir(decoded,bbox,identifier)
            try: prior=json.loads(meta_path.read_text()) if meta_path.exists() else {}
            except (OSError,ValueError): prior={}
            match=re.search(r"_(\d{2}[A-Z]{3}\d{4}_\d{4})_",identifier);observation_time=None
            if match:
                try: observation_time=datetime.strptime(match.group(1),"%d%b%Y_%H%M").replace(tzinfo=timezone.utc)
                except ValueError: pass
            source_time=iso(observation_time) if observation_time else entry.get("updated")
            result={"provider":"MOSDAC / SAC-ISRO INSAT-3DS","product":dataset_id,"identifier":identifier,
                    "source":"https://mosdac.gov.in/downloadapi-manual","source_time":source_time,"observation_time":source_time,
                    "catalog_updated_time":entry.get("updated"),"catalog_checked_time":iso(utc_now()),
                    "retrieval_time":prior.get("retrieval_time",iso(datetime.fromtimestamp(file_path.stat().st_mtime,timezone.utc))),
                    "units":"K","channel":"IMG_TIR1","display_type":"calibrated satellite brightness temperature visualization",
                    "validation_status":"NUMERICAL / PRODUCT LUT + GEOLOCATION RANGE CHECKS PASSED",
                    "note":"INSAT-3DS TIR1 brightness temperatures use the product temperature LUT and native per-pixel geolocation. Colours visualize kelvin values; they are not retrieved cloud-top heights.",
                    "coverage":{"west":bbox[0],"south":bbox[1],"east":bbox[2],"north":bbox[3]},
                    "cache_file":identifier,"cache_status":"CACHED VERIFIED ARCHIVE GRANULE" if target_time else "CACHED — LATEST CATALOGUE PRODUCT"}
            meta_path.write_text(json.dumps(result))
            return {**result,**decoded,"image_key":key,"image_url":f"/api/nrt/insat/image?key={key}"}
        # The manual's config calls the field username/email; its official
        # client sends that value to the token endpoint under `username`.
        auth=session.post(self.TOKEN_URL,json={"username":username,"password":password},timeout=(8,20))
        if auth.status_code!=200:
            # Do not include response bodies: authentication endpoints may echo submitted fields.
            raise RuntimeError(f"MOSDAC authentication failed (HTTP {auth.status_code}); verify the local account settings and product access")
        try: token=auth.json().get("access_token")
        except (ValueError,AttributeError) as exc: raise RuntimeError("MOSDAC authentication response was invalid") from exc
        if not token: raise RuntimeError("MOSDAC authentication response did not provide an access token")
        response=session.get(self.DOWNLOAD_URL,headers={"Authorization":f"Bearer {token}"},params={"id":record_id},timeout=(10,180),stream=True)
        if response.status_code!=200:
            raise RuntimeError(f"MOSDAC product download failed (HTTP {response.status_code})")
        tmp=file_path.with_suffix(file_path.suffix+".part")
        total=0
        try:
            with tmp.open("wb") as out:
                for chunk in response.iter_content(chunk_size=1024*1024):
                    if not chunk: continue
                    if total==0 and not chunk.startswith(b"\x89HDF\r\n\x1a\n"):
                        raise RuntimeError("MOSDAC response did not begin with an HDF5 signature")
                    total+=len(chunk)
                    if total>1_500_000_000: raise RuntimeError("MOSDAC product exceeds the 1.5 GB safety limit")
                    out.write(chunk)
            if total<8: raise RuntimeError("MOSDAC download was empty or truncated")
            tmp.replace(file_path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        finally:
            response.close()
        try: decoded=self.decode_ir(file_path,bbox)
        except Exception:
            file_path.unlink(missing_ok=True)
            raise
        match=re.search(r"_(\d{2}[A-Z]{3}\d{4}_\d{4})_",identifier)
        observation_time=None
        if match:
            try: observation_time=datetime.strptime(match.group(1),"%d%b%Y_%H%M").replace(tzinfo=timezone.utc)
            except ValueError: pass
        source_time=iso(observation_time) if observation_time else entry.get("updated")
        result={"provider":"MOSDAC / SAC-ISRO INSAT-3DS","product":dataset_id,"identifier":identifier,
                "source":"https://mosdac.gov.in/downloadapi-manual","source_time":source_time,"observation_time":source_time,"catalog_updated_time":entry.get("updated"),
                "retrieval_time":iso(utc_now()),"units":"K","channel":"IMG_TIR1",
                "display_type":"calibrated satellite brightness temperature visualization","validation_status":"NUMERICAL / PRODUCT LUT + GEOLOCATION RANGE CHECKS PASSED",
                "note":"INSAT-3DS TIR1 brightness temperatures use the product temperature LUT and native per-pixel geolocation. Colours visualize kelvin values; they are not retrieved cloud-top heights.",
                "coverage":{"west":bbox[0],"south":bbox[1],"east":bbox[2],"north":bbox[3]},
                "cache_file":identifier,"cache_status":"ARCHIVED VERIFIED GRANULE" if target_time else "FRESH"}
        meta_path.write_text(json.dumps(result));key=self._render_ir(decoded,bbox,identifier)
        return {**result,**decoded,"image_key":key,"image_url":f"/api/nrt/insat/image?key={key}"}

    def cached_sequence(self, bbox: tuple[float,float,float,float] = NIO_BBOX, limit: int = 4) -> list[dict[str, Any]]:
        """Decode only real granules already verified/downloaded into the local cache."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        def stamp(path: Path) -> datetime:
            match=re.search(r"_(\d{2}[A-Z]{3}\d{4}_\d{4})_",path.name)
            if not match: return datetime.fromtimestamp(path.stat().st_mtime,timezone.utc)
            try: return datetime.strptime(match.group(1),"%d%b%Y_%H%M").replace(tzinfo=timezone.utc)
            except ValueError: return datetime.fromtimestamp(path.stat().st_mtime,timezone.utc)
        paths=sorted(self.cache_dir.glob("3SIMG_*_L1B_STD*.h5"),key=stamp)[-max(1,min(int(limit),4)):]
        frames=[]
        for path in paths:
            decoded=self.decode_ir(path,bbox)
            key=self._render_ir(decoded,bbox,path.name)
            source_time=iso(stamp(path))
            frames.append({"provider":"MOSDAC / SAC-ISRO INSAT-3DS","product":"3SIMG_L1B_STD",
                "identifier":path.name,"observation_time":source_time,"source_time":source_time,
                "retrieval_time":iso(datetime.fromtimestamp(path.stat().st_mtime,timezone.utc)),"units":"K","channel":"IMG_TIR1",
                "data":decoded["data"],"latitude":decoded["latitude"],"longitude":decoded["longitude"],
                "valid_pixels":decoded["valid_pixels"],"shape":decoded["shape"],"image_key":key,
                "image_url":f"/api/nrt/insat/image?key={key}","cache_status":"CACHED VERIFIED GRANULE",
                "validation_status":"PRODUCT LUT + NATIVE GEOLOCATION CHECKS PASSED"})
        return frames

    def status(self, cache_dir: Path) -> dict[str,Any]:
        configured=_mosdac_credentials_available(cache_dir)
        meta_path=self.cache_dir/"insat3ds_latest.json"
        if meta_path.exists():
            try:
                meta=json.loads(meta_path.read_text());p=self.cache_dir/meta.get("cache_file","")
                if p.is_file():
                    source_time=meta.get("observation_time") or meta.get("source_time")
                    try: age=max(0,(utc_now()-datetime.fromisoformat(str(source_time).replace("Z","+00:00"))).total_seconds())
                    except (TypeError,ValueError): age=max(0,time.time()-p.stat().st_mtime)
                    state="AVAILABLE" if age<=3600 else "STALE"
                    return {"provider":self.name,"status":state,"kind":"CALIBRATED NUMERICAL SATELLITE IR","account_configured":configured,"source_time":source_time,"age_seconds":int(age),"last_successful_time":meta.get("retrieval_time"),"product":meta.get("product"),"refresh_interval_seconds":900,"reason":None if state=="AVAILABLE" else "Last verified INSAT observation is over one hour old; a newer product may be unavailable"}
            except (OSError,ValueError): pass
        return {"provider":self.name,"status":"EXPERIMENTAL" if configured else "CONFIGURATION_REQUIRED","kind":"NUMERICAL SATELLITE","account_configured":configured,"dataset_id":_mosdac_settings(cache_dir).get("MOSDAC_DATASET_ID"),"refresh_interval_seconds":900 if configured else None,
                "reason":"No verified recent INSAT granule is cached; NRT structure remains disabled." if configured else "MOSDAC login not set up. INSAT-3DS is optional; Himawari-9 infrared is used instead."}

    def latest_structure(self, center_lat: float, center_lon: float) -> dict[str, Any]:
        """Build a display-only relative IR surface from a verified INSAT scene."""
        # Restrict the payload and mesh to a cyclone-centered window. Values
        # remain native calibrated pixels; the frontend may decimate for display.
        half_lon, half_lat = 18.0, 12.0
        bbox=(center_lon-half_lon,center_lat-half_lat,center_lon+half_lon,center_lat+half_lat)
        try: scene=self.latest_ir(bbox=bbox)
        except Exception:
            scene=self.cached_latest_ir(bbox)
            if scene is None: raise
        values=scene["data"]
        packed=np.frombuffer(base64.b64decode(values["values"]),dtype=np.uint8)
        raw=np.frombuffer(zlib.decompress(packed),dtype="<f4").reshape(values["shape"])
        # A display-only cold-cloud contrast index. It is intentionally not
        # calibrated as a cloud-top height or forecast feature.
        index=np.where(np.isfinite(raw),np.clip((310.0-raw)/100.0,0.0,1.0),np.nan).astype(np.float32)
        return {"timestamp":scene["observation_time"],"storm_id":"insat3ds-nrt","channel":"IMG_TIR1",
                "provider":scene["provider"],"raw_units":"K",
                "method":"relative cold-cloud display index = clip((310 K - INSAT TIR1 brightness temperature) / 100 K, 0, 1); display grid uses native curvilinear geolocation",
                "z_axis":"unitless relative IR convection index; display relief is not physical cloud height",
                "structure_scale_options":[1,5,10,20],"coordinates":{"lat":scene["latitude"],"lon":scene["longitude"]},
                "raw_brightness_temperature":scene["data"],"structure_index":_json_array(index),
                "source_time":scene["observation_time"],"retrieval_time":scene["retrieval_time"],
                "product":scene["product"],"coverage":scene["coverage"],"valid_pixels":scene["valid_pixels"],
                "display_note":scene.get("note","INSAT-3DS product-LUT brightness temperatures with native per-pixel curvilinear geolocation; 3D relief encodes a relative IR index. Display decimation does not modify source values."),
                "cache_status":scene.get("cache_status","FRESH"),"validation_status":scene.get("validation_status")}

    def structure_sequence(self, center_lat: float, center_lon: float, limit: int = 4) -> dict[str, Any]:
        """Return display encodings for the real, locally cached INSAT frames."""
        half_lon = min(18.0, 9.0 / max(0.35, math.cos(math.radians(center_lat))))
        half_lat = 9.0
        bbox=(center_lon-half_lon,center_lat-half_lat,center_lon+half_lon,center_lat+half_lat)
        # Return verified local observations immediately. Source polling happens
        # in the NRT status/satellite refresh path; tying 3D scene rendering to a
        # MOSDAC network/download request can otherwise leave the view spinning
        # for tens of seconds. Each cached frame retains its actual timestamp.
        refresh_error = "Sequence uses locally cached verified granules; source freshness is shown separately in NRT status."
        cached = self.cached_sequence(bbox=bbox, limit=limit)
        frames=[]
        for scene in cached:
            data=scene["data"]
            packed=np.frombuffer(base64.b64decode(data["values"]),dtype=np.uint8)
            raw=np.frombuffer(zlib.decompress(packed),dtype="<f4").reshape(data["shape"])
            index=np.where(np.isfinite(raw),np.clip((310.0-raw)/100.0,0.0,1.0),np.nan).astype(np.float32)
            frames.append({"timestamp":scene["observation_time"],"storm_id":"insat3ds-nrt","channel":"IMG_TIR1",
                "provider":scene["provider"],"raw_units":"K",
                "method":"relative cold-cloud display index = clip((310 K - INSAT TIR1 brightness temperature) / 100 K, 0, 1); display grid uses native curvilinear geolocation",
                "z_axis":"unitless relative IR convection index; display relief is not physical cloud height",
                "structure_scale_options":[1,5,10,20],"coordinates":{"lat":scene["latitude"],"lon":scene["longitude"]},
                "raw_brightness_temperature":data,"structure_index":_json_array(index),
                "source_time":scene["observation_time"],"retrieval_time":scene["retrieval_time"],
                "product":scene["product"],"coverage":scene.get("coverage",bbox),"valid_pixels":scene["valid_pixels"],
                "identifier":scene["identifier"],"image_url":scene["image_url"],"cache_status":scene["cache_status"],
                "display_note":"Source brightness temperatures, native geolocation, and masks are retained. Display relief encodes a relative IR index only; no cloud-height retrieval is performed."})
        return {"provider":self.name,"product":"3SIMG_L1B_STD","channel":"IMG_TIR1","units":"K",
            "center":{"latitude":center_lat,"longitude":center_lon},"frames":frames,
            "refresh_error":refresh_error,"motion_method":"DISCRETE VERIFIED INSAT OBSERVATIONS; no synthetic meteorological frames"}


def _oisst_nio_subset(ds: xr.Dataset, var: str, lat_name: str, lon_name: str):
    """Select native OISST cells and normalize 0..360 longitude to -180..180."""
    lats=np.asarray(ds[lat_name].values,dtype=np.float32)
    raw_lons=np.asarray(ds[lon_name].values,dtype=np.float32)
    norm_lons=((raw_lons+180.0)%360.0)-180.0
    lat_idx=np.flatnonzero((lats>=NIO_BBOX[1])&(lats<=NIO_BBOX[3]))
    lon_idx=np.flatnonzero((norm_lons>=NIO_BBOX[0])&(norm_lons<=NIO_BBOX[2]))
    lon_idx=lon_idx[np.argsort(norm_lons[lon_idx])]
    subset=ds[var].isel({lat_name:lat_idx,lon_name:lon_idx})
    vals=np.asarray(subset.squeeze().values,dtype=np.float32)
    return vals,lats[lat_idx],norm_lons[lon_idx]


class NearRealTimeProvider:
    """Small interface shared by the separately isolated live-source adapters."""
    name = "provider"

    def status(self, cache_dir: Path) -> dict[str, Any]:
        raise NotImplementedError


class SatelliteProvider(NearRealTimeProvider):
    name = "nasa_gibs"

    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir

    def latest(self, force: bool = False, bbox: tuple[float, float, float, float] = NIO_BBOX) -> dict[str, Any]:
        result = self._latest(force, bbox)
        # Label freshness by the product's own date, not by when it was downloaded:
        # a just-downloaded image of an old product date is not fresh.
        try:
            product = datetime.fromisoformat(str(result.get("observation_time"))[:10]).replace(tzinfo=timezone.utc)
            age_hours = (utc_now() - product).total_seconds() / 3600
        except ValueError:
            return result
        if age_hours > 48:
            label = f"STALE PRODUCT · {int(age_hours // 24)} days old"
            status = str(result.get("cache_status", ""))
            # Keep the cache-fallback wording first when this is a last-success copy.
            return {**result, "cache_status": f"{status} · {label}" if status.startswith("CACHED") else label,
                    "validation_status": "STALE / VISUAL_ONLY", "product_age_hours": round(age_hours, 1)}
        return {**result, "product_age_hours": round(age_hours, 1)}

    def _latest(self, force: bool = False, bbox: tuple[float, float, float, float] = NIO_BBOX) -> dict[str, Any]:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        west, south, east, north = (round(float(v), 3) for v in bbox)
        if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
            raise ValueError("Satellite bbox must be ordered geographic coordinates")
        cache_key = "nio" if (west, south, east, north) == tuple(NIO_BBOX) else hashlib.sha1(",".join(map(str, (west, south, east, north))).encode()).hexdigest()[:12]
        image_path = self.cache_dir / ("gibs_viirs_nio.png" if cache_key == "nio" else f"gibs_viirs_{cache_key}.png")
        meta_path = self.cache_dir / ("gibs_viirs_nio.json" if cache_key == "nio" else f"gibs_viirs_{cache_key}.json")
        cached: dict[str, Any] | None = None
        if meta_path.exists():
            try: cached = json.loads(meta_path.read_text())
            except (OSError, ValueError): cached = None
        # Refresh a visual daily composite once an hour; preserve last success on failure.
        def product_is_recent(meta: dict[str, Any]) -> bool:
            try:
                day = datetime.strptime(str(meta.get("observation_time", ""))[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            except ValueError:
                return False
            return utc_now() - day < timedelta(days=3)
        if not force and image_path.exists() and cached and product_is_recent(cached) and time.time() - image_path.stat().st_mtime < 3600:
            return {**cached, "image_url": f"/api/nrt/satellite/image?key={cache_key}", "cache_key":cache_key, "cache_status": "CACHED", "retrieval_time": iso(datetime.fromtimestamp(image_path.stat().st_mtime, timezone.utc))}
        try:
            s = _http()
            caps = s.get(GIBS_CAPS, timeout=(5, 15)); caps.raise_for_status()
            root = ET.fromstring(caps.content)
            layer_name, date = pick_gibs_truecolor(root)
            width = 1200
            height = max(360, min(1000, round(width * (north - south) / (east - west))))
            params = {"SERVICE":"WMS", "REQUEST":"GetMap", "VERSION":"1.1.1", "LAYERS":layer_name,
                      "STYLES":"", "SRS":"EPSG:4326", "BBOX":",".join(map(str,(west,south,east,north))),
                      "WIDTH":str(width), "HEIGHT":str(height), "FORMAT":"image/png", "TRANSPARENT":"TRUE", "TIME":date}
            # Today's daily composite fills in pass by pass; early in the UTC day the
            # basin can still be empty. Step back a day until the image has data.
            first_day = datetime.strptime(date, "%Y-%m-%d")
            response = None
            for back in range(3):
                params["TIME"] = (first_day - timedelta(days=back)).strftime("%Y-%m-%d")
                candidate = s.get(GIBS_MAP, params=params, timeout=(5, 30)); candidate.raise_for_status()
                if not candidate.headers.get("content-type", "").startswith("image/"):
                    raise RuntimeError("GIBS returned a non-image response")
                response = candidate
                if image_coverage(candidate.content) >= 0.35:
                    break
            date = params["TIME"]
            temp = image_path.with_suffix(".tmp")
            temp.write_bytes(response.content); temp.replace(image_path)
            result = {"provider":gibs_provider_label(layer_name), "product":layer_name,
                      "observation_time":date, "observation_time_precision":"product date (UTC); granule times not exposed in this WMS image",
                      "ingestion_time":iso(utc_now()), "units":"rendered RGB; not physical units", "processing_level":"rendered corrected-reflectance visualization",
                      "coverage":{"west":west,"south":south,"east":east,"north":north},
                      "source":GIBS_MAP, "latency_seconds":None, "validation_status":"VISUAL_ONLY / UNVALIDATED",
                      "display_type":"rendered imagery", "image_url":f"/api/nrt/satellite/image?key={cache_key}", "cache_key":cache_key, "cache_status":"FRESH",
                      "retrieval_time":iso(utc_now()), "note":"Daily polar-orbiting composite. Product date is not a per-pixel overpass timestamp; cloud and swath gaps may occur."}
            meta_path.write_text(json.dumps(result))
            return result
        except Exception as exc:
            if image_path.exists() and cached:
                return {**cached, "image_url":f"/api/nrt/satellite/image?key={cache_key}", "cache_key":cache_key, "cache_status":"CACHED — LAST SUCCESSFUL OBSERVATION",
                        "provider_error":str(exc), "validation_status":"STALE / VISUAL_ONLY"}
            raise RuntimeError(f"NASA GIBS unavailable: {exc}") from exc

    def cached_image(self, key: str) -> Path:
        if key != "nio" and not re.fullmatch(r"[a-f0-9]{12}", key):
            raise ValueError("Invalid satellite cache key")
        path = self.cache_dir / ("gibs_viirs_nio.png" if key == "nio" else f"gibs_viirs_{key}.png")
        if not path.is_file():
            raise FileNotFoundError("No successful NASA GIBS image is cached for this view")
        return path

    def status(self, cache_dir: Path) -> dict[str, Any]:
        try:
            value = self.latest()
            date=datetime.fromisoformat(value["observation_time"].replace("Z","+00:00")).replace(tzinfo=timezone.utc)
            stale=bool(value.get("provider_error")) or (utc_now()-date).total_seconds()>48*3600
            return {"provider":self.name,"status":"STALE" if stale else "AVAILABLE",
                    "last_successful_time":value.get("retrieval_time"),"product":GIBS_LAYER,"kind":"VISUAL ONLY"}
        except Exception as exc:
            return {"provider":self.name,"status":"UNAVAILABLE","reason":str(exc),"kind":"VISUAL ONLY"}


class SSTProvider(NearRealTimeProvider):
    name = "noaa_oisst"

    def __init__(self, cache_dir: Path): self.cache_dir=cache_dir

    def latest(self) -> dict[str, Any]:
        self.cache_dir.mkdir(parents=True, exist_ok=True);_prune(self.cache_dir,"oisst_*",10)
        now=utc_now(); errors=[]
        # OISST is a daily analysis; probe the last four dates to tolerate publication delay.
        for offset in range(1,5):
            day=(now-timedelta(days=offset)).date(); date=day.strftime("%Y%m%d")
            path=self.cache_dir/f"oisst_{date}.nc"
            meta_path=self.cache_dir/f"oisst_{date}.json"
            urls=[f"{OISST_BASE}/{day:%Y%m}/oisst-avhrr-v02r01.{date}.nc",
                  f"{OISST_BASE}/{day:%Y%m}/oisst-avhrr-v02r01.{date}_preliminary.nc"]
            try:
                source_url=None
                if meta_path.exists():
                    try: source_url=json.loads(meta_path.read_text()).get("source")
                    except (OSError,ValueError): source_url=None
                if not path.exists():
                    r=None; url=urls[0]
                    for candidate in urls:
                        attempt=_http().get(candidate,timeout=(5,20))
                        if attempt.ok:
                            r=attempt;url=candidate;break
                    if r is None:
                        raise RuntimeError("NOAA NCEI has not published this analysis date")
                    if len(r.content)<100_000 or not r.content.startswith(b"CDF") and not r.content.startswith(b"\x89HDF"):
                        raise RuntimeError("unexpected or truncated NetCDF response")
                    tmp=path.with_suffix(".tmp"); tmp.write_bytes(r.content); tmp.replace(path)
                    source_url=url
                if not source_url: source_url=urls[0]
                with NETCDF_LOCK:
                    with xr.open_dataset(path,decode_cf=True,mask_and_scale=True) as ds:
                        lat_name="lat" if "lat" in ds.coords else "latitude"
                        lon_name="lon" if "lon" in ds.coords else "longitude"
                        var="sst" if "sst" in ds else next(k for k in ds.data_vars if "sst" in k.lower())
                        vals,subset_lats,subset_lons=_oisst_nio_subset(ds,var,lat_name,lon_name)
                        y=subset_lats.tolist(); x=subset_lons.tolist()
                        units=ds[var].attrs.get("units","degree_C")
                        is_preliminary="_preliminary" in source_url
                        status="preliminary" if is_preliminary else "final"
                meta_path.write_text(json.dumps({"source":source_url,"analysis_date":day.isoformat()}))
                return {"provider":"NOAA NCEI OISST v2.1 AVHRR", "product":"oisst-avhrr-v02r01 daily analysis",
                        "analysis_date":day.isoformat(),"observation_time":None, "ingestion_time":iso(now),
                        "units":units,"processing_level":"daily 0.25-degree blended analysis","provisional_status":status,
                        "processing_performed":"Downloaded NOAA daily analysis, decoded NetCDF, selected native NIO grid cells; no interpolation",
                        "coverage":{"west":NIO_BBOX[0],"south":NIO_BBOX[1],"east":NIO_BBOX[2],"north":NIO_BBOX[3]},
                        "source":source_url,"latency_seconds":None,"data_age_seconds":(now-datetime.combine(day,datetime.min.time(),timezone.utc)).total_seconds(),
                        "validation_status":"NUMERICAL / UNVALIDATED FOR HISTORICAL MODEL", "coordinates":{"lat":y,"lon":x},
                        "data":_json_array(vals),"cache_status":"CACHED" if path.stat().st_mtime < time.time()-30 else "FRESH",
                        "note":"NRT layer kept outside data/raw historical dataset; early OISST analyses may be revised."}
            except Exception as exc: errors.append(f"{date}: {exc}")
        raise RuntimeError("NOAA OISST unavailable: "+"; ".join(errors))

    def status(self, cache_dir: Path) -> dict[str, Any]:
        try:
            d=self.latest(); return {"provider":self.name,"status":"AVAILABLE","last_successful_time":d["ingestion_time"],"kind":"NUMERICAL"}
        except Exception as exc: return {"provider":self.name,"status":"UNAVAILABLE","reason":str(exc),"kind":"NUMERICAL"}


class EnvironmentProvider(NearRealTimeProvider):
    name="noaa_gfs"

    def __init__(self,cache_dir:Path): self.cache_dir=cache_dir

    def latest(self) -> dict[str, Any]:
        self.cache_dir.mkdir(parents=True,exist_ok=True);_prune(self.cache_dir,"gfs_*.grib2",3)
        try:
            import cfgrib  # noqa: F401
        except ImportError as exc: raise RuntimeError("GRIB2 decoder (cfgrib + ecCodes) is not installed") from exc
        now=utc_now(); errors=[]; cached=sorted(self.cache_dir.glob("gfs_*.grib2"),key=lambda p:p.stat().st_mtime,reverse=True)
        path=cached[0] if cached and time.time()-cached[0].stat().st_mtime<3600 else None
        cycle=None; forecast_hour=6; cache_fallback=False
        if path is None:
            # Try plausible recent six-hour cycles, newest first. Failed cycles do not affect other providers.
            cursor=now.replace(minute=0,second=0,microsecond=0)
            cursor=cursor.replace(hour=(cursor.hour//6)*6)-timedelta(hours=6)
            for age in range(0,37,6):
                candidate=cursor-timedelta(hours=age); stamp=candidate.strftime("%Y%m%d%H")
                date=candidate.strftime("%Y%m%d"); hh=candidate.strftime("%H")
                filename=f"gfs.t{hh}z.pgrb2.0p25.f{forecast_hour:03d}"
                url=f"https://nomads.ncep.noaa.gov/pub/data/nccf/com/gfs/prod/gfs.{date}/{hh}/atmos/{filename}"
                params={"dir":f"/gfs.{date}/{hh}/atmos","file":filename,"subregion":"",
                        "leftlon":GFS_BBOX[0],"rightlon":GFS_BBOX[2],"toplat":GFS_BBOX[3],"bottomlat":GFS_BBOX[1],
                        "var_UGRD":"on","var_VGRD":"on","var_PRMSL":"on",
                        "lev_850_mb":"on","lev_200_mb":"on","lev_mean_sea_level":"on"}
                try:
                    response=_http().get(GFS_BASE,params=params,timeout=(5,50))
                    if not response.ok or len(response.content)<1000 or b"error" in response.content[:512].lower():
                        errors.append(f"{stamp}: NOMADS filter unavailable ({response.status_code})");continue
                    path=self.cache_dir/f"gfs_{stamp}_f006.grib2";tmp=path.with_suffix(".tmp");tmp.write_bytes(response.content);tmp.replace(path)
                    path.with_suffix(".json").write_text(json.dumps({"source_url":response.url,"product_file":filename,"retrieval_time":iso(utc_now())}))
                    cycle=candidate
                    break
                except Exception as exc: errors.append(f"{stamp}: {exc}")
        else:
            import re
            match=re.search(r"gfs_(\d{10})_f(\d+)",path.name)
            if match: cycle=datetime.strptime(match.group(1),"%Y%m%d%H").replace(tzinfo=timezone.utc);forecast_hour=int(match.group(2))
        if path is None and cached:
            path=cached[0];cache_fallback=True
            import re
            match=re.search(r"gfs_(\d{10})_f(\d+)",path.name)
            if match: cycle=datetime.strptime(match.group(1),"%Y%m%d%H").replace(tzinfo=timezone.utc);forecast_hour=int(match.group(2))
        if path is None: raise RuntimeError("NOAA NOMADS GFS unavailable: "+"; ".join(errors[-3:]))
        import cfgrib
        NETCDF_LOCK.acquire()
        try:
            ds=xr.open_dataset(path,engine="cfgrib",backend_kwargs={"filter_by_keys":{"typeOfLevel":"isobaricInhPa"},"indexpath":""})
            try:
                lat_name="latitude" if "latitude" in ds.coords else "lat";lon_name="longitude" if "longitude" in ds.coords else "lon"
                lat=np.asarray(ds[lat_name].values,dtype=np.float32);lon=np.asarray(ds[lon_name].values,dtype=np.float32)
                if lon.min()>=0 and GFS_BBOX[0]<0:
                    raise RuntimeError("GFS longitude normalization for wrapped NIO bbox is not configured")
                lat_slice=slice(GFS_BBOX[3],GFS_BBOX[1]) if lat[0]>lat[-1] else slice(GFS_BBOX[1],GFS_BBOX[3])
                sub=ds.sel({lat_name:lat_slice,lon_name:slice(GFS_BBOX[0],GFS_BBOX[2])})
                def field(var:str,level:int)->np.ndarray:
                    if var not in sub: raise RuntimeError(f"GFS field {var} missing from decoded GRIB")
                    da=sub[var]
                    lev=next((d for d in da.dims if "isobaric" in d.lower()),None)
                    if lev: da=da.sel({lev:level})
                    return np.asarray(da.squeeze().values,dtype=np.float32)
                u850=field("u",850);v850=field("v",850);u200=field("u",200);v200=field("v",200)
                coords_lat=np.asarray(sub[lat_name].values,dtype=np.float32);coords_lon=np.asarray(sub[lon_name].values,dtype=np.float32)
            finally: ds.close()
            surf=xr.open_dataset(path,engine="cfgrib",backend_kwargs={"filter_by_keys":{"typeOfLevel":"meanSea"},"indexpath":""})
            try:
                var="prmsl" if "prmsl" in surf else next((k for k in surf.data_vars if "prmsl" in k.lower()),None)
                if not var: raise RuntimeError("GFS mean sea-level pressure missing from decoded GRIB")
                slat="latitude" if "latitude" in surf.coords else "lat";slon="longitude" if "longitude" in surf.coords else "lon"
                s=surf[var].sel({slat:lat_slice,slon:slice(GFS_BBOX[0],GFS_BBOX[2])})
                mslp=np.asarray(s.squeeze().values,dtype=np.float32)
                units=str(surf[var].attrs.get("units","Pa"))
                if units.lower() in ("pa","pascal","pascals"): mslp=mslp/100.0
            finally: surf.close()
        except Exception as exc: raise RuntimeError(f"GFS GRIB2 decode failed: {exc}") from exc
        finally: NETCDF_LOCK.release()
        valid=cycle+timedelta(hours=forecast_hour) if cycle else None
        try: source_url=json.loads(path.with_suffix(".json").read_text()).get("source_url",GFS_BASE)
        except (OSError,ValueError): source_url=GFS_BASE
        return {"provider":"NOAA/NCEP GFS via NOMADS","product":"GFS 0.25-degree pressure-level GRIB2 subset",
                "model_cycle":iso(cycle) if cycle else None,"forecast_hour":forecast_hour,"valid_time":iso(valid) if valid else None,
                "ingestion_time":iso(utc_now()),"units":{"u":"m s-1","v":"m s-1","mslp":"hPa"},
                "processing_level":"GFS forecast/model guidance; not an observation or NCEP/NCAR reanalysis",
                "processing_performed":"NOMADS spatial subset, GRIB2 decode, pressure-level selection; map derives wind magnitude from U/V; MSLP converted Pa to hPa when needed",
                "grid_resolution_degrees":0.25,"coverage":{"west":GFS_BBOX[0],"south":GFS_BBOX[1],"east":GFS_BBOX[2],"north":GFS_BBOX[3]},
                "source":source_url,"cache_status":"CACHED — LAST SUCCESSFUL FORECAST" if cache_fallback else "CACHED" if time.time()-path.stat().st_mtime>30 else "FRESH",
                "validation_status":"STALE CACHED MODEL GUIDANCE" if cache_fallback else "MODEL GUIDANCE / UNVALIDATED FOR HISTORICAL MODEL",
                "coordinates":{"lat":coords_lat.tolist(),"lon":coords_lon.tolist()},
                "fields":{"u850":_json_array(u850),"v850":_json_array(v850),"u200":_json_array(u200),"v200":_json_array(v200),"mslp_hpa":_json_array(mslp)},
                "note":"850/200-hPa wind components and mean sea-level pressure from the same GFS cycle; no fields enter historical forecasting."}

    def status(self,cache_dir:Path)->dict[str,Any]:
        try:
            self.latest()
            return {"provider":self.name,"status":"AVAILABLE","kind":"MODEL GUIDANCE"}
        except Exception as exc: return {"provider":self.name,"status":"UNAVAILABLE","reason":str(exc),"kind":"MODEL GUIDANCE"}


class CycloneTrackProvider(NearRealTimeProvider):
    name="imd_rsmc_new_delhi"

    def status(self,cache_dir:Path)->dict[str,Any]:
        return IMDPublicBulletinProvider(cache_dir).status(cache_dir)


def provider_inventory(cache_dir:Path)->list[dict[str,Any]]:
    results=[]; sat_meta=cache_dir/"gibs_viirs_nio.json";sat_png=cache_dir/"gibs_viirs_nio.png"
    if sat_png.exists() and sat_meta.exists():
        try:
            item=json.loads(sat_meta.read_text()); obs=datetime.fromisoformat(item["observation_time"].replace("Z","+00:00"));obs=obs.replace(tzinfo=obs.tzinfo or timezone.utc);stale=(utc_now()-obs).total_seconds()>48*3600
            results.append({"provider":"nasa_gibs","status":"STALE" if stale else "AVAILABLE","last_successful_time":item.get("retrieval_time"),"product":GIBS_LAYER,"kind":"VISUAL ONLY","refresh_interval_seconds":3600,"source_time":item.get("observation_time")})
        except Exception: results.append({"provider":"nasa_gibs","status":"STALE","kind":"VISUAL ONLY"})
    else: results.append({"provider":"nasa_gibs","status":"UNAVAILABLE","reason":"No successful provider request or cached image yet","kind":"VISUAL ONLY"})
    sst_files=sorted(cache_dir.glob("oisst_*.nc"),key=lambda p:p.stat().st_mtime,reverse=True)
    sst_age_days=None
    if sst_files:
        try: sst_age_days=(utc_now().date()-datetime.strptime(sst_files[0].stem.split("_")[-1],"%Y%m%d").date()).days
        except ValueError: sst_age_days=0
    sst_state="STALE" if sst_age_days is not None and sst_age_days>3 else "AVAILABLE" if sst_files else "UNAVAILABLE"
    results.append({"provider":"noaa_oisst","status":sst_state,"last_successful_time":iso(datetime.fromtimestamp(sst_files[0].stat().st_mtime,timezone.utc)) if sst_files else None,"kind":"NUMERICAL","refresh_interval_seconds":86400,"source_time":sst_files[0].stem.removeprefix("oisst_") if sst_files else None,"reason":"Last cached analysis is more than three days old" if sst_state=="STALE" else None if sst_files else "No successful analysis downloaded yet"})
    gfs_files=sorted(cache_dir.glob("gfs_*.grib2"),key=lambda p:p.stat().st_mtime,reverse=True)
    gfs_age=(time.time()-gfs_files[0].stat().st_mtime) if gfs_files else None
    results.append({"provider":"noaa_gfs","status":"STALE" if gfs_age is not None and gfs_age>12*3600 else "AVAILABLE" if gfs_files else "UNAVAILABLE","last_successful_time":iso(datetime.fromtimestamp(gfs_files[0].stat().st_mtime,timezone.utc)) if gfs_files else None,"kind":"MODEL GUIDANCE","refresh_interval_seconds":3600,"reason":"Using cached cycle; refresh failed or no newer cycle available" if gfs_age is not None and gfs_age>12*3600 else None if gfs_files else "No verified forecast subset cached yet"})
    fixes=CycloneTrackProvider().status(cache_dir);fixes["refresh_interval_seconds"]=900;results.append(fixes)
    results.append({"provider":"noaa_himawari_hsd","status":"EXPERIMENTAL","kind":"NUMERICAL SATELLITE","refresh_interval_seconds":None,"reason":"Public account-free HSD bucket is confirmed, but the segmented binary decoder, calibration, geolocation, and quality checks are not verified in this Python 3.9 runtime."})
    results.append(MosdacProvider(cache_dir).status(cache_dir))
    return results


def overall_status(cache_dir:Path)->dict[str,Any]:
    providers=provider_inventory(cache_dir)
    insat=next((item for item in providers if item.get("provider")=="mosdac_insat3ds"),{})
    ir_status="AVAILABLE" if insat.get("status") in ("AVAILABLE","STALE") else "UNAVAILABLE"
    return {"mode":"near_real_time_observation","forecast":{"status":"UNAVAILABLE","label":"Experimental / unavailable pending NRT validation"},
            "ir_structure":{"status":ir_status,"label":"INSAT relative IR structure · experimental display" if ir_status=="AVAILABLE" else "3D structure unavailable · calibrated INSAT IR required"},"providers":providers,
            "updated_at":iso(utc_now()),"historical_replay_separate":True}
