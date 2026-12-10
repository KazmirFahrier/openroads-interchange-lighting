"""Fetch the existing-ground DEM for the site.

Source: USGS 3DEP 1 m bare-earth DEM (the national staging of New York State's LiDAR collections; the
1 m tiles at this site come from the lidar project named in data/dem/README.md), read through the USGS
3DEPElevation ImageServer `exportImage` call, which resamples (bilinear) into the requested grid.

The grid is NAD83 / New York West, Central or East (US survey feet) per the site's zone, at CELL_FT spacing,
32-bit float elevations in metres (NAVD88), converted here to US survey feet.

Usage: python src/dem.py   (writes data/dem/raw/export.tif and data/dem/existing_ground.npz)
"""
from __future__ import annotations

import json
import pathlib
import urllib.parse
import urllib.request

import numpy as np
import tifffile

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "dem"
SERVICE = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage"
USFT = 1200.0 / 3937.0      # metres per US survey foot

SITE = json.loads((ROOT / "data" / "site.json").read_text())
CELL_FT = SITE["dem_cell_ft"]


def fetch():
    x0, y0, x1, y1 = SITE["dem_bbox_ft"]
    nx, ny = int(round((x1 - x0) / CELL_FT)), int(round((y1 - y0) / CELL_FT))
    q = {
        "bbox": f"{x0},{y0},{x1},{y1}", "bboxSR": SITE["epsg"], "imageSR": SITE["epsg"],
        "size": f"{nx},{ny}", "format": "tiff", "pixelType": "F32", "interpolation": "RSP_BilinearInterpolation",
        "noData": -9999, "f": "image",
    }
    url = SERVICE + "?" + urllib.parse.urlencode(q)
    OUT.mkdir(parents=True, exist_ok=True)
    raw = OUT / "raw"
    raw.mkdir(exist_ok=True)
    tif = raw / "export.tif"
    with urllib.request.urlopen(url, timeout=300) as r:
        tif.write_bytes(r.read())
    z = tifffile.imread(tif).astype(np.float64)
    if z.shape != (ny, nx):
        raise SystemExit(f"unexpected raster shape {z.shape}, wanted {(ny, nx)}")
    if (z <= -9000).any():
        raise SystemExit("DEM has no-data cells inside the site box")
    z_ft = z / USFT
    # Row 0 of the image is the north edge. Store south-up so z[i, j] is at (x0 + (j+.5)c, y0 + (i+.5)c).
    z_ft = z_ft[::-1, :]
    np.savez_compressed(OUT / "existing_ground.npz", z=z_ft, x0=x0, y0=y0, cell=CELL_FT, epsg=SITE["epsg"])
    print(f"DEM {nx} x {ny} cells at {CELL_FT} ft, z {z_ft.min():.1f} to {z_ft.max():.1f} ft")


import functools


@functools.lru_cache(None)
def load():
    d = np.load(OUT / "existing_ground.npz")
    return d["z"], float(d["x0"]), float(d["y0"]), float(d["cell"])


def sample(x, y, z=None, x0=None, y0=None, c=None):
    """Bilinear elevation (ft) at state-plane x, y (ft)."""
    if z is None:
        z, x0, y0, c = load()
    fx = (np.asarray(x) - x0) / c - 0.5
    fy = (np.asarray(y) - y0) / c - 0.5
    j = np.clip(np.floor(fx).astype(int), 0, z.shape[1] - 2)
    i = np.clip(np.floor(fy).astype(int), 0, z.shape[0] - 2)
    tx, ty = fx - j, fy - i
    return (z[i, j] * (1 - tx) * (1 - ty) + z[i, j + 1] * tx * (1 - ty)
            + z[i + 1, j] * (1 - tx) * ty + z[i + 1, j + 1] * tx * ty)


if __name__ == "__main__":
    fetch()
