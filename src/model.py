"""Shared site model: alignments, profiles, typical sections, pavement areas, physical gores.

Typical sections (assumed; roadway design is not in this project's scope, the corridor only has to set
pole bases and slopes):
  SR 917 barrel: two 12 ft lanes, 4 ft left (median) shoulder, 10 ft right shoulder, 2% cross slope.
  Ramps: one 14 ft lane, 4 ft left shoulder, 8 ft right shoulder.
  CR 45: two 11 ft lanes, 5 ft shoulders.
Traced centerlines: the SR 917 barrel trace is the middle of its two lanes; the ramp and CR 45 traces are
the middle of the traveled way.
"""
from __future__ import annotations

import functools
import json
import math
import pathlib
import sys

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import dem  # noqa: E402
from geometry import HAlign, prof_eval  # noqa: E402

# (left edge, right edge) of traveled way and of shoulders, ft from the trace, + right of travel
SECTION = {
    "SR917": {"lanes": (-12.0, 12.0), "shoulders": (-16.0, 22.0)},
    "RAMP": {"lanes": (-7.0, 7.0), "shoulders": (-11.0, 15.0)},
    "CR45": {"lanes": (-11.0, 11.0), "shoulders": (-16.0, 16.0)},
}
NAMES = {"SR917_NB": "SR 917 NB", "SR917_SB": "SR 917 SB", "RAMP_A": "Ramp A", "RAMP_B": "Ramp B",
         "RAMP_C": "Ramp C", "RAMP_D": "Ramp D", "CR45": "CR 45"}
# Ramp gores: ramp, mainline barrel, kind (exit: gore is where the ramp leaves; entrance: where it joins)
GORES = {"A": ("RAMP_A", "SR917_NB", "exit"), "B": ("RAMP_B", "SR917_NB", "entrance"),
         "C": ("RAMP_C", "SR917_SB", "exit"), "D": ("RAMP_D", "SR917_SB", "entrance")}


def kind(name):
    return "SR917" if name.startswith("SR917") else "RAMP" if name.startswith("RAMP") else "CR45"


class Align:
    def __init__(self, name, d):
        self.name, self.d = name, d
        self.h = HAlign(d["pis"], d["radii"])
        self.v = np.array(d["vpis"], float)
        self.vc = d["vcurves"]
        self.length = self.h.length
        self.sec = SECTION[kind(name)]

    def xy(self, s, off=0.0):
        p, u = self.h.point(s)
        n = np.array([u[1], -u[0]])     # right-hand normal
        return p + n * off

    def z(self, s):
        return float(prof_eval(self.v, self.vc, np.array([s]))[0])

    def z_at(self, s, off):
        """Finished-grade elevation at a station and offset. CR 45: normal crown, profile grade at the trace
        (offset 0) and 2% down to each side. SR 917 barrels and ramps: one plane at 2%, profile grade at the left
        lane edge (offset lanes[0]), falling to the right across the lanes and both shoulders."""
        zc = self.z(s)
        if kind(self.name) == "CR45":
            return zc - 0.02 * abs(off)
        return zc - 0.02 * (off - self.sec["lanes"][0])

    @functools.cached_property
    def _tree(self):
        from scipy.spatial import cKDTree
        ss = np.arange(0, self.length, 0.5)
        ss = np.append(ss, self.length)
        pts = np.array([self.h.point(t)[0] for t in ss])
        return ss, pts, cKDTree(pts)

    def station_offset(self, x, y):
        """Station and offset (+ right of travel) of a point, from the nearest of 0.5 ft samples and a
        projection on the local chord (error well under 0.01 ft at these radii)."""
        ss, pts, tree = self._tree
        k = int(tree.query([x, y])[1])
        k = min(max(k, 0), len(ss) - 2)
        a, b = pts[k], pts[k + 1]
        if k > 0 and np.hypot(x - pts[k - 1][0], y - pts[k - 1][1]) < np.hypot(x - b[0], y - b[1]):
            a, b, k = pts[k - 1], pts[k], k - 1
        u = (b - a) / np.hypot(*(b - a))
        t = float(np.dot([x - a[0], y - a[1]], u))
        s = ss[k] + t
        off = -(u[0] * (y - a[1]) - u[1] * (x - a[0]))
        return float(s), float(off)

    def edge(self, off, s0=0.0, s1=None, step=5.0):
        s1 = self.length if s1 is None else s1
        ss = list(np.arange(s0, s1, step)) + [s1]
        return np.array([self.xy(s, off) for s in ss])

    def strip(self, lo, hi, s0=0.0, s1=None):
        a = self.edge(lo, s0, s1)
        b = self.edge(hi, s0, s1)
        return Polygon(np.vstack([a, b[::-1]])).buffer(0)

    def station_label(self, s):
        return f"{int(s // 100)}+{s % 100:05.2f}"


@functools.lru_cache(None)
def aligns():
    g = json.loads((ROOT / "data" / "geometry.json").read_text())
    return {k: Align(k, v) for k, v in g["alignments"].items()}


@functools.lru_cache(None)
def pavement():
    """Paved area (lanes + shoulders) of each alignment, and all of it together."""
    A = aligns()
    parts = {k: a.strip(*a.sec["shoulders"]) for k, a in A.items()}
    return parts, unary_union(list(parts.values()))


@functools.lru_cache(None)
def gores():
    """Physical gore of each ramp: the point on the ramp trace where its left shoulder edge first separates
    from the barrel's right shoulder edge (paved areas stop touching), with the ramp station, the barrel
    station and the gore nose point. For an exit ramp this is searched from the diverge forward; for an
    entrance ramp from the merge backward."""
    A = aligns()
    out = {}
    for g, (rname, mname, kind_) in GORES.items():
        r, m = A[rname], A[mname]
        m_edge = LineString(m.edge(m.sec["shoulders"][1]))
        ss = np.arange(0, r.length, 1.0)
        if kind_ == "entrance":
            ss = ss[::-1]
        found = None
        for s in ss:
            p = Point(r.xy(s, r.sec["shoulders"][0]))
            if p.distance(m_edge) > 0.5 and not m_edge.buffer(0.5).contains(p):
                # check we are past the region where the ramp overlaps the barrel
                pm = m.station_offset(*p.coords[0])
                if pm[1] > m.sec["shoulders"][1]:
                    found = s
                    break
        nose = r.xy(found, r.sec["shoulders"][0])
        sm, om = m.station_offset(*nose)
        out[g] = {"ramp": rname, "barrel": mname, "kind": kind_, "ramp_sta": float(found), "barrel_sta": float(sm),
                  "barrel_off": float(om), "xy": [float(nose[0]), float(nose[1])]}
    return out


def ground(x, y):
    return float(dem.sample(np.array([x]), np.array([y]))[0])


def ground_slope(x, y, ux, uy, run=8.0):
    """Rise over run of the existing ground across a line through (x, y) along unit vector (ux, uy)."""
    z1 = ground(x - ux * run / 2, y - uy * run / 2)
    z2 = ground(x + ux * run / 2, y + uy * run / 2)
    return (z2 - z1) / run
