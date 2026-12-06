"""Infrared map tiles repainted in Ocean-Eye's own calm palette.

NASA GIBS serves Band 13 infrared with a rainbow enhancement (green, yellow, red, black) that
drowns out everything drawn on top of it. Each tile is decoded back to approximate cloud-top
temperature (the same decoder the cloud analysis uses) and repainted:

* clear sky and warm low cloud: see-through, so the dark base map shows;
* ordinary cloud: soft grey to white;
* the cold, high storm tops that matter for cyclones: cyan, blue, violet, a glowing near-white core.
"""
from __future__ import annotations

import io
import re
import threading
from collections import OrderedDict
from pathlib import Path

import numpy as np
import requests
from PIL import Image

from cycloneai.api.himawari_ir import _smooth, decode_brightness_temperature

GIBS_TILE = ("https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/{layer}/default/{time}/"
             "GoogleMapsCompatible_Level6/{z}/{y}/{x}.png")
LAYERS = {"Himawari_AHI_Band13_Clean_Infrared", "GOES-West_ABI_Band13_Clean_Infrared", "GOES-East_ABI_Band13_Clean_Infrared"}
TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
MAX_ZOOM = 6

# Cloud-top temperature (deg C) -> RGBA. Interpolated between stops.
STOPS: list[tuple[float, tuple[int, int, int, int]]] = [
    (-80, (250, 236, 255, 245)),
    (-75, (214, 170, 255, 240)),
    (-70, (150, 128, 255, 232)),
    (-63, (82, 156, 255, 225)),
    (-55, (132, 214, 255, 212)),
    (-45, (226, 233, 240, 196)),
    (-30, (178, 186, 197, 150)),
    (-12, (120, 129, 142, 72)),
    (6, (80, 88, 100, 0)),
]
# "Natural": white cloud that thickens with height, like a satellite photo over a blue ocean.
NATURAL: list[tuple[float, tuple[int, int, int, int]]] = [
    (-82, (255, 255, 255, 228)),
    (-70, (242, 246, 251, 205)),
    (-58, (218, 226, 236, 172)),
    (-45, (190, 201, 214, 132)),
    (-30, (160, 173, 190, 88)),
    (-15, (138, 152, 170, 45)),
    (0, (120, 135, 155, 0)),
]
PALETTES = {
    "enhanced": (np.array([s[0] for s in STOPS], np.float32), np.array([s[1] for s in STOPS], np.float32)),
    "natural": (np.array([s[0] for s in NATURAL], np.float32), np.array([s[1] for s in NATURAL], np.float32)),
}

_MEMORY: OrderedDict[str, bytes] = OrderedDict()
_LOCK = threading.Lock()
_SESSION = requests.Session()
_SESSION.headers["User-Agent"] = "Ocean-Eye/1.0 (cyclone viewer)"
EMPTY = b""


def paint(bt_k: np.ndarray, style: str = "enhanced") -> np.ndarray:
    """Brightness temperature (K, NaN = no data) -> RGBA uint8 image in the chosen palette."""
    _T, _C = PALETTES[style]
    c = bt_k - 273.15
    rgba = np.zeros(bt_k.shape + (4,), dtype=np.uint8)
    ok = np.isfinite(c)
    if ok.any():
        for ch in range(4):
            rgba[..., ch][ok] = np.interp(c[ok], _T, _C[:, ch]).round().astype(np.uint8)
    return rgba


def coldest_greys(png: bytes, bt: np.ndarray, z: int) -> np.ndarray:
    """Re-label GIBS's coldest tops, which its scale paints near-black then grey again.

    Below about -76 C the enhancement runs dark red -> black -> grey, so the coldest cloud looks
    like warm sea to a colour decoder. A grey patch almost entirely ringed by cloud colder than
    -65 C, and bigger than an eye, is the coldest cloud top, not open water.
    """
    from scipy import ndimage

    rgba = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA")).astype(np.int16)
    rgb = rgba[..., :3]
    grey = (rgba[..., 3] >= 128) & ((rgb.max(axis=2) - rgb.min(axis=2)) <= 28)
    cold = np.isfinite(bt) & (bt < 273.15 - 65)
    if not grey.any() or not cold.any():
        return bt
    labels, n = ndimage.label(grey)
    eye_px = 450 / 4 ** max(0, 6 - z)  # an eye up to ~30 km across, in pixels at this zoom
    out = bt.copy()
    # Near-black would mean a surface near +50 C, which tropical seas never reach: in GIBS's
    # scale it only appears just past dark red, on the coldest tops.
    near_black = grey & (rgb.max(axis=2) < 40)
    out[near_black] = 273.15 - 82
    for i, sl in enumerate(ndimage.find_objects(labels), start=1):
        if sl is None:
            continue
        pad = tuple(slice(max(0, s.start - 2), s.stop + 2) for s in sl)
        comp = labels[pad] == i
        area = int(comp.sum())
        if area <= eye_px:
            continue
        border = ndimage.binary_dilation(comp, iterations=2) & ~comp & ~grey[pad]
        if border.sum() >= 8 and cold[pad][border].mean() >= 0.85:
            out[pad][comp] = 273.15 - 85
    # Small no-data specks inside cloud (decoder misses at colour-scale joins): fill from around them.
    holes, n = ndimage.label(~np.isfinite(out))
    for i, sl in enumerate(ndimage.find_objects(holes), start=1):
        if sl is None:
            continue
        pad = tuple(slice(max(0, s.start - 2), s.stop + 2) for s in sl)
        comp = holes[pad] == i
        if comp.sum() > 400:
            continue
        ring = ndimage.binary_dilation(comp, iterations=2) & ~comp
        vals = out[pad][ring]
        if ring.sum() >= 6 and np.isfinite(vals).all():
            out[pad][comp] = float(np.median(vals))
    return out


def repaint(png: bytes, style: str = "natural", z: int = 6) -> bytes:
    """Any GIBS Band 13 picture (tile or regional image) repainted in an Ocean-Eye palette."""
    style = style if style in PALETTES else "natural"
    bt = decode_brightness_temperature(png)
    bt = coldest_greys(png, bt, z)
    if np.isfinite(bt).any():
        bt = _smooth(bt)
    buf = io.BytesIO()
    Image.fromarray(paint(bt, style), "RGBA").save(buf, format="PNG", optimize=False)
    return buf.getvalue()


def _empty_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (256, 256), (0, 0, 0, 0)).save(buf, format="PNG")
    return buf.getvalue()


def valid(layer: str, time: str, z: int, y: int, x: int) -> bool:
    return layer in LAYERS and bool(TIME.match(time)) and 0 <= z <= MAX_ZOOM and 0 <= x < 2 ** z and 0 <= y < 2 ** z


def tile(cache_dir: Path, layer: str, time: str, z: int, y: int, x: int, style: str = "enhanced") -> bytes:
    """Repainted PNG for one GIBS tile; cached in memory and on disk (tiles of a past time never change)."""
    style = style if style in PALETTES else "natural"
    key = f"{style}/{layer}/{time}/{z}/{y}/{x}"
    with _LOCK:
        if key in _MEMORY:
            _MEMORY.move_to_end(key)
            return _MEMORY[key]
    path = cache_dir / "ir_tiles" / f"{key.replace('/', '_').replace(':', '')}.png"
    if path.is_file():
        data = path.read_bytes()
    else:
        resp = _SESSION.get(GIBS_TILE.format(layer=layer, time=time, z=z, y=y, x=x), timeout=20)
        if resp.status_code != 200 or not resp.content.startswith(b"\x89PNG"):
            return _empty_png()
        data = repaint(resp.content, style, z)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        _prune(path.parent)
    with _LOCK:
        _MEMORY[key] = data
        while len(_MEMORY) > 600:
            _MEMORY.popitem(last=False)
    return data


def _prune(folder: Path, keep: int = 4000) -> None:
    files = list(folder.glob("*.png"))
    if len(files) <= keep * 1.1:
        return
    files.sort(key=lambda p: p.stat().st_mtime)
    for p in files[: len(files) - keep]:
        p.unlink(missing_ok=True)
