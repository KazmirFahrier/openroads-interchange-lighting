"""Lighting model and point-by-point illuminance (horizontal, on the pavement) against RP-8.

Calculation zones (pavement: lanes and shoulders; each grid point takes the grade of its own roadway):
  Gore A to D: the barrel from 500 ft upstream to 100 ft downstream of an exit gore (mirrored for an
    entrance), plus the ramp from its taper to 300 ft past the gore. RP-8-22 partial interchange lighting,
    expressway, R3 pavement: 9 lux (0.84 fc) average maintained, Eavg/Emin 3.0.
  Terminal W and E: CR 45 within 150 ft of each ramp terminal plus the last/first 150 ft of both ramps.
    Lit like a full intersection of two collectors (the county road between the terminals is lit), low
    pedestrian activity: 12 lux (1.1 fc), Eavg/Emin 4.0.
  Underpass NB and SB: CR 45 under each SR 917 deck (collector criteria, 6 lux, 4.0).
  CR 45 between the terminals (the rest of it): collector, R3, low pedestrian activity: 6 lux (0.56 fc), 4.0.
Values: ANSI/IES RP-8-22 as reproduced in WisDOT TEOpS 11-4 (April 2024), Tables 1 and 2 of 11-4-2 and
Table 2 of 11-4-5. RP-8-25 itself is not public; check these against it before any real use.

Method: E = I(C, gamma) cos(gamma) / d^2 x LLF for every luminaire at every grid point (5 ft design grid,
1 ft check grid; the 5 ft points are a subset of the 1 ft points), with C = 0 out along the davit arm, from the
manufacturers' IES files (type C). The SR 917 decks block light: a ray from a luminaire to a point that passes
through a deck slab (deck outline, top of deck to the bottom of the girders) adds nothing.

Luminaires:
  Type S light standard (670.15114510) on a breakaway transformer base (670.19) and a foundation (670.0108):
    luminaire height = existing ground at the pole (LiDAR DEM) + 4 in. foundation reveal + 17 in. transformer
    base + pole shaft (29.5 to 36 ft, chosen for about 40 ft above the nearest shoulder edge) + 4 ft davit rise;
    the 14 3/4 ft davit reaches 14 ft back over the road. LED Type III, 100 W or 172 W.
  Underdeck luminaires (HDM 12.7.2) under the SR 917 decks over CR 45: lens at the bottom-flange line, aimed
    across CR 45, Type II photometry scaled to 3,000 / 4,500 / 6,000 lm packages.

Layout: see layout.py (mixed-integer program over candidate sites, zone groups, 5 ft and 1 ft checks, placement
rules R1 to R6 and R8 in the final run).
"""
from __future__ import annotations

import functools
import json
import math
import pathlib
import sys

import numpy as np
from shapely.geometry import Point
from shapely.ops import unary_union
import shapely
from shapely import vectorized

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))
import ies  # noqa: E402
import model as M  # noqa: E402

LLF = 0.85            # LLD 0.95 (LED, L90 at end of the maintenance period) x LDD 0.90 (medium dirt, 3 yr cleaning)
ARM_REACH = 14.0      # horizontal reach of the 14 3/4 ft davit arm, ft
ARM_RISE = 4.0        # vertical rise of the davit arm, ft
REVEAL = 4.0 / 12     # foundation reveal, HDM 12: no more than 100 mm (4 in.) above ground
T_BASE = 17.0 / 12    # breakaway transformer base (670.19) between foundation and pole shaft: 17 in. high, as the
                      # common aluminum base (FDOT Index 17515); assumed, NYSDOT standard sheet not checked
POLE_LEN = (29.5, 36.0)   # Type S light standard, 670.15114510
TARGET_MH = 40.0      # mounting height wanted above the nearest pavement, ft
BEHIND_SHOULDER = 6.0     # pole offset beyond the outside edge of shoulder, ft
GRID = 5.0
FC = 10.7639          # lux per footcandle
SHADE = True          # bridge decks block light (set False to reproduce the unshaded numbers)

# luminaire types: photometry file, description, NYSDOT item, intensity multiplier, input watts
UD_FILE_LM, UD_FILE_W = 9709.0, 58.68     # type2.ies (Leotek GCM1-60J-MV-40K-2R-XX-095): flux and input watts
UD_ITEM = "670.00910011"                  # LED UNDERDECK LUMINAIRE (PIN-only precedent: a project special item)
LUM = {"L172": ("first_type3.ies", "LED, Type III, 172 W, 25,836 lm (Leotek GCL1-80J-MV-40K-3R-XX-255)", "670.01111302", 1.0, 172.3),
       "L100": ("type3.ies", "LED, Type III, 100 W, 14,786 lm (Leotek GCM2-60J-MV-40K-3R-XX-155)", "670.01101302", 1.0, 100.0)}
# Underdeck luminaires (HDM 12.7.2): a Type II LED optic on the underside of the SR 917 decks, in a girder bay
# with the lens at the bottom-flange line. Lumen packages are the Leotek GCM1 Type II test scaled to a lower
# drive current (the candela distribution is the same optic; the multiplier is the lumen ratio, as in the
# manufacturer's own scaled files). Watts scale with lumens at the tested efficacy (165 lm/W), which is
# conservative: LEDs are more efficient at lower drive currents.
for _lm in (3000, 4500, 6000):
    _w = round(UD_FILE_W * _lm / UD_FILE_LM)
    LUM[f"U{_lm // 100}"] = ("type2.ies", f"LED underdeck luminaire, Type II, {_w} W, {_lm:,} lm "
                             f"(Leotek GCM1-60J-MV-40K-2R photometry x {_lm / UD_FILE_LM:.3f})", UD_ITEM,
                             _lm / UD_FILE_LM, float(_w))
UNDERDECK_DROP = 0.25   # optical centre below the bottom of the girders (lens at the bottom-flange line), ft
UD_HOUSING = 0.25       # luminaire housing below the optical centre, ft (for the vertical clearance check)
MIN_VERT_CLEAR = 14.5   # HDM Chapter 2: 14 ft 6 in. minimum vertical clearance over a non-freeway road

CRIT = {"gore": (9.0, 3.0), "terminal": (12.0, 4.0), "cr": (6.0, 4.0), "underpass": (6.0, 4.0)}


ZONE_ALIGNS = {}


def zones():
    A = M.aligns()
    G = M.gores()
    z, al = {}, {}
    for g, v in G.items():
        r, m = A[v["ramp"]], A[v["barrel"]]
        bs, rs = v["barrel_sta"], v["ramp_sta"]
        if v["kind"] == "exit":
            b0, b1, r0, r1 = bs - 500, bs + 100, 0.0, rs + 300
        else:
            b0, b1, r0, r1 = bs - 100, bs + 500, rs - 300, r.length
        poly = unary_union([m.strip(*m.sec["shoulders"], max(b0, 0), min(b1, m.length)),
                            r.strip(*r.sec["shoulders"], max(r0, 0), min(r1, r.length))])
        z[f"Gore {g}"] = ("gore", poly)
        al[f"Gore {g}"] = (v["barrel"], v["ramp"])
    cr = A["CR45"]
    tw, te = 1496.8, 2314.4
    z["Terminal W"] = ("terminal", unary_union([cr.strip(*cr.sec["shoulders"], tw - 150, tw + 150),
                                                A["RAMP_C"].strip(*A["RAMP_C"].sec["shoulders"], A["RAMP_C"].length - 150, A["RAMP_C"].length),
                                                A["RAMP_D"].strip(*A["RAMP_D"].sec["shoulders"], 0, 150)]))
    al["Terminal W"] = ("CR45", "RAMP_C", "RAMP_D")
    z["Terminal E"] = ("terminal", unary_union([cr.strip(*cr.sec["shoulders"], te - 150, te + 150),
                                                A["RAMP_A"].strip(*A["RAMP_A"].sec["shoulders"], A["RAMP_A"].length - 150, A["RAMP_A"].length),
                                                A["RAMP_B"].strip(*A["RAMP_B"].sec["shoulders"], 0, 150)]))
    al["Terminal E"] = ("CR45", "RAMP_A", "RAMP_B")
    crs = cr.strip(*cr.sec["shoulders"], tw + 150, te - 150)
    # CR 45 pavement under each SR 917 bridge deck: its own zone (underpass), the rest of the county road
    # between the terminals is the CR zone
    for (poly, _, _), name in zip(decks(), ("Underpass NB", "Underpass SB")):
        z[name] = ("underpass", crs.intersection(poly))
        al[name] = ("CR45",)
    z["CR 45 between terminals"] = ("cr", crs)
    al["CR 45 between terminals"] = ("CR45",)
    # zones do not overlap: later zones lose what earlier ones hold
    taken = None
    out = {}
    for k in ["Terminal W", "Terminal E", "Underpass NB", "Underpass SB", "CR 45 between terminals",
              "Gore A", "Gore B", "Gore C", "Gore D"]:
        t, p = z[k]
        if taken is not None:
            p = p.difference(taken)
        taken = p if taken is None else taken.union(p)
        out[k] = (t, p)
    ZONE_ALIGNS.update(al)
    return out


def zone_z(name, X, Y):
    """Finished grade at grid points of a calculation zone, on that zone's own pavement."""
    return pavement_z(X, Y, ZONE_ALIGNS[name])


def grid_points(poly, step):
    x0, y0, x1, y1 = poly.bounds
    xs = np.arange(math.floor(x0 / step) * step + step / 2, x1, step)
    ys = np.arange(math.floor(y0 / step) * step + step / 2, y1, step)
    X, Y = np.meshgrid(xs, ys)
    X, Y = X.ravel(), Y.ravel()
    m = vectorized.contains(poly, X, Y)
    return X[m], Y[m]


def pavement_z(X, Y, aligns=None):
    """Finished grade at points: from the first alignment (of `aligns`, in order, or of all) whose pavement
    holds the point. Where two pavements overlap in plan (CR 45 under the SR 917 bridges) the order decides
    which surface the point is on, so calculation zones pass their own alignments (see zone_z)."""
    A = M.aligns()
    P, _ = M.pavement()
    if aligns is not None:
        A = {k: A[k] for k in aligns}
        P = {k: P[k] for k in aligns}
    Z = np.full(len(X), np.nan)
    for k, a in A.items():
        m = np.isnan(Z) & vectorized.contains(P[k], X, Y)
        for i in np.where(m)[0]:
            s, o = a.station_offset(X[i], Y[i])
            Z[i] = a.z_at(s, o)
    left = np.where(np.isnan(Z))[0]
    for i in left:                  # edge slivers of the zone polygons: use the nearest pavement (within 1 ft)
        pt = Point(X[i], Y[i])
        k = min(P, key=lambda k: P[k].distance(pt))
        if P[k].distance(pt) > 1.0:
            raise SystemExit(f"grid point {X[i]:.1f},{Y[i]:.1f} is {P[k].distance(pt):.2f} ft off every pavement")
        s, o = A[k].station_offset(X[i], Y[i])
        Z[i] = A[k].z_at(s, o)
    return Z


class Pole:
    kind = "pole"

    def __init__(self, pid, align, sta, off, lum, aim=None):
        A = M.aligns()
        a = A[align]
        self.id, self.align, self.sta, self.off, self.lum = pid, align, float(sta), float(off), lum
        self.x, self.y = a.xy(sta, off)
        p0, u = a.h.point(sta)
        n = np.array([u[1], -u[0]])          # right normal
        side = 1 if off > 0 else -1
        self.arm = -side * n if aim is None else np.array(aim)     # arm points back over the road
        self.lx, self.ly = np.array([self.x, self.y]) + self.arm * ARM_REACH
        self.ground = M.ground(self.x, self.y)
        self.base = self.ground + REVEAL                 # top of the foundation
        self.shaft_base = self.base + T_BASE             # top of the transformer base = bottom of the pole shaft
        road = a.z_at(sta, a.sec["shoulders"][1 if off > 0 else 0])
        want = road + TARGET_MH - ARM_RISE - self.shaft_base
        self.pole_len = min(max(round(want * 2) / 2, POLE_LEN[0]), POLE_LEN[1])
        self.lz = self.shaft_base + self.pole_len + ARM_RISE
        self.mh = self.lz - a.z_at(*a.station_offset(self.lx, self.ly))

    def dict(self):
        return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in
                {"id": self.id, "align": self.align, "sta": self.sta, "off": self.off, "lum": self.lum,
                 "x": float(self.x), "y": float(self.y), "ground": float(self.ground), "pole_len": float(self.pole_len),
                 "foundation_top": float(self.base), "shaft_base": float(self.shaft_base),
                 "lum_x": float(self.lx), "lum_y": float(self.ly), "lum_z": float(self.lz), "mh": float(self.mh),
                 "arm_deg": float(math.degrees(math.atan2(self.arm[1], self.arm[0]))), "kind": self.kind}.items()}


class Underdeck:
    """LED underdeck luminaire on the underside of an SR 917 deck over CR 45, aimed across CR 45 toward its
    centreline (C = 0 of the Type II optic points across the road, its long throw runs along it)."""
    kind = "underdeck"

    def __init__(self, pid, sta, off, lum, deck):
        a = M.aligns()["CR45"]
        poly, top, soffit = decks()[deck]
        self.id, self.align, self.sta, self.off, self.lum, self.deck = pid, "CR45", float(sta), float(off), lum, int(deck)
        self.x, self.y = a.xy(sta, off)
        p0, u = a.h.point(sta)
        n = np.array([u[1], -u[0]])
        self.arm = -(1 if off > 0 else -1) * n
        self.lx, self.ly = self.x, self.y
        self.soffit = soffit
        self.lz = soffit - UNDERDECK_DROP
        self.road = a.z_at(sta, off)
        self.ground = self.road
        self.pole_len = 0.0
        self.mh = self.lz - self.road
        self.clearance = self.lz - UD_HOUSING - self.road

    def dict(self):
        return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in
                {"id": self.id, "align": self.align, "sta": self.sta, "off": self.off, "lum": self.lum,
                 "kind": self.kind, "deck": DECK_NAMES[self.deck], "deck_index": self.deck,
                 "x": float(self.x), "y": float(self.y), "ground": float(self.road), "pole_len": 0.0,
                 "lum_x": float(self.lx), "lum_y": float(self.ly), "lum_z": float(self.lz), "mh": float(self.mh),
                 "soffit": float(self.soffit), "clearance": float(self.clearance),
                 "arm_deg": float(math.degrees(math.atan2(self.arm[1], self.arm[0])))}.items()}


def from_dict(d):
    """Rebuild a luminaire from its layout JSON entry."""
    if d.get("kind") == "underdeck":
        return Underdeck(d["id"], d["sta"], d["off"], d["lum"], d["deck_index"])
    return Pole(d["id"], d["align"], d["sta"], d["off"], d["lum"])


DECK_NAMES = ("SR 917 NB bridge", "SR 917 SB bridge")
DECK_DEPTH = 4.5      # deck + girders below the finished grade of the SR 917 bridges, ft (assumed; no bridge plans)
PARAPET = 1.5         # bridge parapet width beyond each shoulder edge, ft


@functools.lru_cache(None)
def decks():
    """Opaque slabs of the two SR 917 bridges over CR 45: plan footprint (shoulder edge + parapet, between
    the bridge stations traced from OSM) with the top and the underside elevations at mid-span. Piers and
    abutments are not modeled."""
    A = M.aligns()
    g = json.loads((ROOT / "data" / "geometry.json").read_text())["alignments"]
    out = []
    for k in ("SR917_NB", "SR917_SB"):
        a = A[k]
        for s0, s1 in g[k]["bridge_stations"]:
            s0, s1 = min(s0, s1), max(s0, s1)
            if s1 - s0 < 1:
                continue
            lo, hi = a.sec["shoulders"][0] - PARAPET, a.sec["shoulders"][1] + PARAPET
            sm = (s0 + s1) / 2
            top = max(a.z_at(sm, lo), a.z_at(sm, hi))
            out.append((a.strip(lo, hi, s0, s1), top, min(a.z_at(sm, lo), a.z_at(sm, hi)) - DECK_DEPTH))
    return out


@functools.lru_cache(None)
def deck_info():
    """(alignment, start station, end station) of each deck, in the order of decks()."""
    g = json.loads((ROOT / "data" / "geometry.json").read_text())["alignments"]
    out = []
    for k in ("SR917_NB", "SR917_SB"):
        for s0, s1 in g[k]["bridge_stations"]:
            s0, s1 = min(s0, s1), max(s0, s1)
            if s1 - s0 >= 1:
                out.append((k, s0, s1))
    return out


def shaded(lx, ly, lz, X, Y, Z):
    """True where the straight line from the luminaire to the point passes through a bridge slab."""
    out = np.zeros(len(X), bool)
    for poly, top, soffit in decks():
        for zp in (top, soffit):
            m = ((Z < zp) & (lz > zp)) | ((Z > zp) & (lz < zp))
            if not m.any():
                continue
            t = (lz - zp) / (lz - Z[m])
            xs, ys = lx + t * (X[m] - lx), ly + t * (Y[m] - ly)
            out[np.where(m)[0][shapely.contains_xy(poly, xs, ys)]] = True
    return out


_TABS = {}


def tab(lum):
    f = LUM[lum][0]
    if f not in _TABS:
        _TABS[f] = ies.table(ies.IES(ROOT / "data" / "photometry" / f), 0.5)
    return _TABS[f]


def illum(pole, X, Y, Z):
    """Horizontal illuminance (lux) from one luminaire at points (ft), maintained (x LLF)."""
    dx, dy, dz = X - pole.lx, Y - pole.ly, pole.lz - Z
    d2 = dx * dx + dy * dy + dz * dz
    gamma = np.degrees(np.arctan2(np.hypot(dx, dy), dz))
    c = np.degrees(np.arctan2(dy, dx) - math.atan2(pole.arm[1], pole.arm[0]))
    I = ies.lookup(tab(pole.lum), c, gamma) * LUM[pole.lum][3]
    e_fc = I * (dz / np.sqrt(d2)) / d2            # cd / ft^2 = footcandles
    e_fc = np.where(dz > 0, e_fc, 0.0)
    if SHADE:
        e_fc = np.where(shaded(pole.lx, pole.ly, pole.lz, X, Y, Z), 0.0, e_fc)
    return e_fc * LLF * FC


def evaluate(poles, Zs, step=GRID):
    out = {}
    for k, (t, poly) in Zs.items():
        X, Y = grid_points(poly, step)
        Z = zone_z(k, X, Y)
        E = sum((illum(p, X, Y, Z) for p in poles), np.zeros(len(X)))
        tgt, ratio = CRIT[t]
        avg, mn, mx = float(E.mean()), float(E.min()), float(E.max())
        out[k] = {"type": t, "area_sf": round(poly.area), "points": len(X), "avg_lux": round(avg, 2), "min_lux": round(mn, 2),
                  "max_lux": round(mx, 2), "avg_fc": round(avg / FC, 2), "avg_min": round(avg / mn, 2) if mn > 0 else None,
                  "max_min": round(mx / mn, 2) if mn > 0 else None, "target_lux": tgt, "target_ratio": ratio,
                  "pass": bool(avg >= tgt and mn > 0 and avg / mn <= ratio)}
    return out
