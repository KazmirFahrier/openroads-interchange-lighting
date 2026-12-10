"""LandXML 1.2 export of the existing ground (TIN) and the traced alignments with their profiles.

EG surface: the LiDAR DEM sampled on a GRID_FT grid inside the project boundary (alignments buffered by
BUFFER_FT), triangulated (Delaunay); triangles outside the boundary are dropped. Alignments: the fitted
tangent/curve chains (data/geometry.json) with PVIs and parabolic vertical curves. Units US survey feet,
NAD83 / New York West (ftUS), EPSG 2262. LandXML point order is northing, easting, elevation.

Run: python src/landxml.py  -> build/landxml/CR45_SR917_Interchange.xml
"""
from __future__ import annotations

import datetime
import pathlib
import sys
from xml.sax.saxutils import escape

import numpy as np
from scipy.spatial import Delaunay
from shapely.geometry import LineString, Point
from shapely.ops import unary_union
import shapely

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import dem  # noqa: E402
import model as M  # noqa: E402

GRID_FT = 10.0
BUFFER_FT = 350.0
OUT = ROOT / "build" / "landxml"
NAME = {"SR917_NB": "SR917-NB", "SR917_SB": "SR917-SB", "RAMP_A": "RAMP-A", "RAMP_B": "RAMP-B",
        "RAMP_C": "RAMP-C", "RAMP_D": "RAMP-D", "CR45": "CR45"}


def boundary():
    A = M.aligns()
    lines = [LineString(a.edge(0.0, step=10.0)) for a in A.values()]
    return unary_union([l.buffer(BUFFER_FT) for l in lines]).simplify(5.0)


def surface():
    z, x0, y0, c = dem.load()
    bnd = boundary()
    minx, miny, maxx, maxy = bnd.bounds
    xs = np.arange(np.ceil(max(minx, x0 + c) / GRID_FT) * GRID_FT, min(maxx, x0 + (z.shape[1] - 2) * c), GRID_FT)
    ys = np.arange(np.ceil(max(miny, y0 + c) / GRID_FT) * GRID_FT, min(maxy, y0 + (z.shape[0] - 2) * c), GRID_FT)
    X, Y = np.meshgrid(xs, ys)
    X, Y = X.ravel(), Y.ravel()
    keep = shapely.contains_xy(bnd.buffer(GRID_FT * 1.5), X, Y)
    X, Y = X[keep], Y[keep]
    Z = np.asarray(dem.sample(X, Y)).ravel()
    tri = Delaunay(np.c_[X, Y])
    cx = X[tri.simplices].mean(axis=1)
    cy = Y[tri.simplices].mean(axis=1)
    inside = shapely.contains_xy(bnd, cx, cy)
    return X, Y, Z, tri.simplices[inside]


def coordgeom(a):
    out = []
    for e in a.h.elements:
        s, t = e["start"], e["end"]
        if e["type"] == "line":
            out.append(f'<Line length="{e["length"]:.4f}"><Start>{s[1]:.4f} {s[0]:.4f}</Start>'
                       f'<End>{t[1]:.4f} {t[0]:.4f}</End></Line>')
        else:
            c, p = e["center"], e["pi"]
            out.append(f'<Curve rot="{e["rot"]}" radius="{e["radius"]:.4f}" length="{e["length"]:.4f}">'
                       f'<Start>{s[1]:.4f} {s[0]:.4f}</Start><Center>{c[1]:.4f} {c[0]:.4f}</Center>'
                       f'<End>{t[1]:.4f} {t[0]:.4f}</End><PI>{p[1]:.4f} {p[0]:.4f}</PI></Curve>')
    return "".join(out)


def profile(a):
    v, vc = a.v, a.vc
    rows = [f"<PVI>{v[0, 0]:.4f} {v[0, 1]:.4f}</PVI>"]
    for j in range(1, len(v) - 1):
        L = vc[j - 1]
        if L and L > 0:
            rows.append(f'<ParaCurve length="{L:.4f}">{v[j, 0]:.4f} {v[j, 1]:.4f}</ParaCurve>')
        else:
            rows.append(f"<PVI>{v[j, 0]:.4f} {v[j, 1]:.4f}</PVI>")
    rows.append(f"<PVI>{v[-1, 0]:.4f} {v[-1, 1]:.4f}</PVI>")
    return f'<Profile name="{NAME[a.name]}"><ProfAlign name="{NAME[a.name]} PGL">{"".join(rows)}</ProfAlign></Profile>'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    X, Y, Z, F = surface()
    A = M.aligns()
    now = datetime.datetime(2026, 12, 10)
    head = (f'<?xml version="1.0" encoding="UTF-8"?>\n<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" '
            f'version="1.2" date="{now:%Y-%m-%d}" time="00:00:00">\n'
            '<Units><Imperial areaUnit="squareFoot" linearUnit="USSurveyFoot" volumeUnit="cubicYard" '
            'temperatureUnit="fahrenheit" pressureUnit="inHG" angularUnit="decimal degrees" '
            'directionUnit="decimal degrees"/></Units>\n'
            '<CoordinateSystem epsgCode="2262" name="NAD83 / New York West (ftUS)"/>\n'
            f'<Project name="{escape("SR 917 at CR 45 Interchange Lighting (fictional)")}"/>\n'
            '<Application name="openroads-interchange-lighting" manufacturer="portfolio" version="1.0"/>\n')
    parts = [head, "<Alignments name=\"Traced centerlines\">\n"]
    for k, a in A.items():
        parts.append(f'<Alignment name="{NAME[k]}" length="{a.length:.4f}" staStart="0.0000" '
                     f'desc="{escape(M.NAMES[k])} (fitted to the OSM trace)"><CoordGeom>{coordgeom(a)}</CoordGeom>'
                     f"{profile(a)}</Alignment>\n")
    parts.append("</Alignments>\n<Surfaces>\n")
    parts.append('<Surface name="EG" desc="Existing ground, NYS 2019 LiDAR via USGS 3DEP 1 m DEM, 10 ft TIN">'
                 '<Definition surfType="TIN"><Pnts>\n')
    parts += [f'<P id="{i + 1}">{y:.3f} {x:.3f} {z:.3f}</P>\n' for i, (x, y, z) in enumerate(zip(X, Y, Z))]
    parts.append("</Pnts><Faces>\n")
    parts += [f"<F>{a + 1} {b + 1} {c + 1}</F>\n" for a, b, c in F]
    parts.append("</Faces></Definition></Surface>\n</Surfaces>\n</LandXML>\n")
    f = OUT / "CR45_SR917_Interchange.xml"
    f.write_text("".join(parts))
    print(f"{f}: {len(X):,} points, {len(F):,} faces, {f.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
