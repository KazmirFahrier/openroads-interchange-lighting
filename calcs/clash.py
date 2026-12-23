"""3D clash check of the proposed lighting / ITS work against the existing drainage and power line, and the conduit
profile.

Proposed elements (sizes assumed from NYSDOT standard sheets 670-01 / 670-02 and typical practice; see the
calculations book for the sources):
  light standard foundation: 24 in. dia. cylinder, top at ground + 4 in., 8 ft long (670.0108)
  CCTV pole foundation: 36 in. dia., 14 ft long
  service cabinet foundation: 4 x 3 ft pad, 3 ft deep
  pull box: 2.5 x 2.5 ft, 3 ft deep (incl. gravel sump)
  conduit: 2 in. (2.375 in. OD) at 30 in. cover in trench; bores (3 in. HDPE) 4 ft below the lowest pavement edge
Existing drainage (data/drainage.json): RCP pipes with outside diameter = inside + 2 x wall (ASTM C76 Wall B:
2.5 in. for 18 in., 3 in. for 24 in.), drop inlet boxes 2 x 3 ft inside, 6 in. walls, from rim to 1 ft below
invert; end sections as 4 x 5 ft boxes to 0.5 ft below invert.
Existing power line (assumed, overhead_line): the wood poles below ground, and the section that runs underground
in conduit 3 ft deep where the line passes under the SR 917 decks (7 in. outside diameter, as modeled).

Clearance criterion: 12 in. (1 ft) between the outside of a proposed element and the outside of an existing
pipe, structure, utility pole or the underground power section (project criterion; matches the common utility
crossing clearance). Hard clash = overlap; soft clash = closer than 12 in.

Conduit profile: where a run crosses a pipe and the 30 in. cover profile does not clear it by 12 in., the
conduit is lowered to pass 12 in. under the pipe (bottom of pipe - 1.1 ft - conduit OD/2, 0.1 ft of margin) for
5 ft each side of the pipe, with 1:1 transitions (the trench is deepened locally). Drainage structures are not
crossed: the conduit routing keeps out of a circle around each one (network.py), so a structure clash can only
come from a pull box or foundation placed too close.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys

import numpy as np
from shapely.geometry import LineString, Point

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src"))
import model as M  # noqa: E402
sys.path.insert(0, str(HERE))
import network as N  # noqa: E402

OUT = HERE / "out"
COVER = 2.5
OD = 2.375 / 12
BORE_DEPTH = 4.0
CLEAR = 1.0
DIP_MARGIN = 0.1     # the lowered conduit is set 0.1 ft below the 12 in. line so the check clears it
WALL = {18: 2.5, 24: 3.0, 15: 2.25, 12: 2.0}
FOUND_POLE = (1.0, 8.0)     # radius, length
FOUND_CAM = (1.5, 14.0)
UG_R = 3.5 / 12              # existing underground power section: outside radius as modeled (ord/export_ord.py)
UPOLE = (0.45, 6.0, 34.0)   # existing wood utility pole: butt radius, set depth, height above ground (40 ft class 4)
OH_SPAN, OH_HEIGHT, OH_BRIDGE_GAP = 180.0, 24.0, 30.0   # existing line: max span, attachment height, deck buffer
PB = (2.5, 2.5, 3.0)
SVC_PAD = (4.0, 3.0, 3.0)


def drainage():
    d = json.loads((ROOT / "data" / "drainage.json").read_text())
    pipes = []
    for p in d["pipes"]:
        ro = (p["dia_in"] + 2 * WALL.get(p["dia_in"], 3.0)) / 24.0
        ri = p["dia_in"] / 24.0
        a = np.array([*p["xy0"], p["inv0"] + ri])
        b = np.array([*p["xy1"], p["inv1"] + ri])
        pipes.append({"id": p["id"], "type": p["type"], "a": a, "b": b, "r": ro})
    boxes = []
    for s in d["structures"]:
        if s["type"].startswith("drop inlet"):
            w, l, bot = 3.0, 4.0, s["invert"] - 1.0
        else:
            w, l, bot = 4.0, 5.0, s["invert"] - 0.5
        boxes.append({"id": s["id"], "type": s["type"], "x": s["xy"][0], "y": s["xy"][1], "hw": w / 2, "hl": l / 2,
                      "top": s["rim"], "bot": bot})
    return pipes, boxes


def overhead_line():
    """The existing overhead 120/240 V line along CR 45 (assumed, OH_LINE_OFF right of the trace): poles at the two
    service drops and either side of the SR 917 decks, the rest spread evenly at spans up to OH_SPAN; under the
    decks the line runs underground in conduit 3 ft deep between riser poles OH_BRIDGE_GAP outside the decks.
    Returns poles [{id, sta, x, y, ground, riser}], overhead spans (3D polylines with 2 ft sag) and the
    underground sections (3D polylines)."""
    import layout as LY
    import lighting as LT
    cr = M.aligns()["CR45"]
    off = LY.OH_LINE_OFF
    line = LineString(cr.edge(off))
    gaps = []
    for poly, _, _ in LT.decks():
        x = line.intersection(poly.buffer(OH_BRIDGE_GAP))
        if not x.is_empty:
            ts = [cr.station_offset(*c)[0] for g in getattr(x, "geoms", [x]) for c in g.coords]
            gaps.append((min(ts), max(ts)))
    merged = []
    for g in sorted(gaps):                       # one underground section under both decks when they are close
        if merged and g[0] - merged[-1][1] < 2 * OH_BRIDGE_GAP:
            merged[-1] = (merged[-1][0], max(merged[-1][1], g[1]))
        else:
            merged.append(g)
    gaps = merged
    fixed = sorted([30.0, cr.length - 30.0] + [sv[2] for sv in N.SERVICES] + [t for g in gaps for t in g])
    sts = []
    for t0, t1 in zip(fixed, fixed[1:]):
        if any(abs(t0 - g[0]) < 0.2 and abs(t1 - g[1]) < 0.2 for g in gaps):
            sts.append(t0)
            continue
        k = int(np.ceil((t1 - t0) / OH_SPAN - 1e-9))
        sts += list(np.linspace(t0, t1, k + 1)[:-1])
    sts.append(fixed[-1])
    poles = []
    for k, t in enumerate(sts):
        x, y = cr.xy(t, off)
        poles.append({"id": f"EX-UP-{k + 1}", "sta": round(float(t), 1), "x": float(x), "y": float(y),
                      "ground": M.ground(x, y), "riser": any(abs(t - g[0]) < 0.2 or abs(t - g[1]) < 0.2 for g in gaps)})
    spans, ug = [], []
    for p0, p1 in zip(poles, poles[1:]):
        z0, z1 = p0["ground"] + OH_HEIGHT, p1["ground"] + OH_HEIGHT
        if any(abs(p0["sta"] - g[0]) < 0.2 and abs(p1["sta"] - g[1]) < 0.2 for g in gaps):
            pts = [(p0["x"], p0["y"], z0)]
            for t in np.linspace(p0["sta"], p1["sta"], 12):
                x, y = cr.xy(t, off)
                pts.append((x, y, M.ground(x, y) - 3.0))
            ug.append(pts + [(p1["x"], p1["y"], z1)])
        else:
            spans.append([(p0["x"] + (p1["x"] - p0["x"]) * f, p0["y"] + (p1["y"] - p0["y"]) * f,
                           z0 + (z1 - z0) * f - 8.0 * f * (1 - f)) for f in np.linspace(0, 1, 9)])
    return {"poles": poles, "spans": spans, "underground": ug}


def seg_seg(p1, q1, p2, q2):
    """Closest distance between 3D segments p1q1 and p2q2."""
    d1, d2, r = q1 - p1, q2 - p2, p1 - p2
    a, e, f = d1 @ d1, d2 @ d2, d2 @ r
    c, b = d1 @ r, d1 @ d2
    den = a * e - b * b
    s = np.clip((b * f - c * e) / den, 0, 1) if den > 1e-12 else 0.0
    t = (b * s + f) / e if e > 1e-12 else 0.0
    if t < 0:
        t, s = 0.0, np.clip(-c / a, 0, 1)
    elif t > 1:
        t, s = 1.0, np.clip((b - c) / a, 0, 1)
    return float(np.linalg.norm(p1 + d1 * s - (p2 + d2 * t)))


def box_dist(x, y, z0, z1, rad, bx):
    """Distance between a vertical cylinder (x, y, z0..z1, radius rad) and a structure box (axis-aligned, an
    approximation that is conservative by the box's rotation)."""
    dx = max(abs(x - bx["x"]) - bx["hw"], 0.0)
    dy = max(abs(y - bx["y"]) - bx["hl"], 0.0)
    dz = max(bx["bot"] - z1, z0 - bx["top"], 0.0)
    h = math.hypot(dx, dy) - rad
    return math.hypot(max(h, 0.0), dz) if h > 0 or dz > 0 else h


def profile(xy, bores, pipes, adjust=True):
    """Conduit centerline profile along a run, sampled every 2 ft: ground - cover (or bore depth), lowered under
    pipes it would not clear. Returns the 3D points and the list of dips made."""
    ln = LineString(xy)
    n = max(2, int(ln.length / 2) + 1)
    ss = np.linspace(0, ln.length, n)
    P = np.array([[ln.interpolate(s).x, ln.interpolate(s).y] for s in ss])
    g = np.array([M.ground(x, y) for x, y in P]).ravel()
    z = g - COVER - OD / 2
    for s0, s1 in bores:
        m = (ss >= s0) & (ss <= s1)
        if m.any():
            z[m] = g[m].min() - BORE_DEPTH
    dips = []
    if adjust:
        for p in pipes:
            pl = LineString([p["a"][:2], p["b"][:2]])
            x = ln.intersection(pl)
            if x.is_empty or x.geom_type != "Point":
                continue
            s = ln.project(x)
            t = pl.project(x) / pl.length
            zc = p["a"][2] + (p["b"][2] - p["a"][2]) * t
            zi = float(np.interp(s, ss, z))
            need = zc - p["r"] - CLEAR - DIP_MARGIN - OD / 2
            if zi - OD / 2 > zc + p["r"] + CLEAR:      # passes over with clearance
                continue
            low = min(zi, need)
            d = np.abs(ss - s)
            dip = low + np.maximum(d - 5.0, 0.0)         # flat 5 ft each side then 1:1 back up
            z = np.minimum(z, dip)
            dips.append({"pipe": p["id"], "station_ft": round(float(s), 1), "conduit_cl": round(float(low), 2),
                         "pipe_bottom": round(float(zc - p["r"]), 2), "cover_ft": round(float(np.interp(s, ss, g)) - float(low), 2)})
    return np.c_[P, z], dips


def check(lay, net, adjust=True):
    pipes, boxes = drainage()
    UP = [(np.array([u["x"], u["y"], u["ground"] - UPOLE[1]]), np.array([u["x"], u["y"], u["ground"]]), u["id"])
          for u in overhead_line()["poles"]]
    UG = [(f"EX-UG-{k + 1}", [np.array(q, float) for q in u]) for k, u in enumerate(overhead_line()["underground"])]
    out, dips_all, power = [], [], []

    def rec_power(elem, kind, P, rad):
        """Clearance of a run (points P) or a vertical element (two points) to the underground power section."""
        for uid, u in UG:
            d = min(seg_seg(p0, p1, u0, u1) for p0, p1 in zip(P, P[1:]) for u0, u1 in zip(u, u[1:])) - UG_R - rad
            power.append((round(float(d), 2), elem, uid))
            rec(elem, kind, uid, d)

    def rec(elem, kind, other, d):
        if d < CLEAR:
            out.append({"element": elem, "kind": kind, "with": other, "clearance_ft": round(float(d), 2),
                        "type": "hard" if d < 0 else "soft"})

    for r in net["runs"]:
        P, dips = profile(r["xy"], _bores(r), pipes, adjust)
        r["z"] = [round(float(v), 2) for v in P[:, 2]]
        r["dips"] = dips
        dips_all += [dict(run=f"{r['from']}-{r['to']}", **d) for d in dips]
        for p in pipes:
            d = min(seg_seg(P[i], P[i + 1], p["a"], p["b"]) for i in range(len(P) - 1)) - p["r"] - OD / 2
            rec(f"conduit {r['from']}-{r['to']}", "conduit", p["id"], d)
        for bx in boxes:
            d = min(box_dist(x, y, z - OD / 2, z + OD / 2, OD / 2, bx) for x, y, z in P[::2])
            rec(f"conduit {r['from']}-{r['to']}", "conduit", bx["id"], d)
        for up in UP:
            d = min(seg_seg(P[i], P[i + 1], up[0], up[1]) for i in range(len(P) - 1)) - UPOLE[0] - OD / 2
            rec(f"conduit {r['from']}-{r['to']}", "conduit", up[2], d)
        rec_power(f"conduit {r['from']}-{r['to']}", "conduit", P, OD / 2)
    fx = net["fiber"]["xy"]
    P, dips = profile(fx, net["fiber"]["bores"], pipes, adjust)
    dips_all += [dict(run="fiber", **d) for d in dips]
    net["fiber"]["z"] = [round(float(v), 2) for v in P[:, 2]]
    for p in pipes:
        d = min(seg_seg(P[i], P[i + 1], p["a"], p["b"]) for i in range(len(P) - 1)) - p["r"] - OD / 2
        rec("fiber conduit", "conduit", p["id"], d)
    for bx in boxes:
        d = min(box_dist(x, y, z - OD / 2, z + OD / 2, OD / 2, bx) for x, y, z in P[::2])
        rec("fiber conduit", "conduit", bx["id"], d)
    for up in UP:
        d = min(seg_seg(P[i], P[i + 1], up[0], up[1]) for i in range(len(P) - 1)) - UPOLE[0] - OD / 2
        rec("fiber conduit", "conduit", up[2], d)
    rec_power("fiber conduit", "conduit", P, OD / 2)
    verts = []
    for pl in lay["poles"]:
        if pl.get("kind", "pole") != "pole":       # underdeck luminaires: on the structure, nothing in the ground
            continue
        top = M.ground(pl["x"], pl["y"]) + 4 / 12
        verts.append((f"foundation {pl['id']}", "foundation", pl["x"], pl["y"], top - FOUND_POLE[1], top, FOUND_POLE[0]))
    for n in net["nodes"]:
        g = n["ground"]
        if n["kind"] == "pullbox":
            verts.append((f"pull box {n['id']}", "pullbox", n["x"], n["y"], g - PB[2], g, PB[0] / 2 * 1.2))
        elif n["kind"] == "service":
            verts.append((f"service {n['id']}", "service", n["x"], n["y"], g - SVC_PAD[2], g, 2.5))
    cid, al, s_cam, o_cam = N.CAMERA                       # camera pole foundation
    cx, cy = M.aligns()[al].xy(s_cam, o_cam)
    top = M.ground(cx, cy) + 4 / 12
    verts.append((f"foundation {cid}", "foundation", cx, cy, top - FOUND_CAM[1], top, FOUND_CAM[0]))
    for name, kind, x, y, z0, z1, rad in verts:
        for p in pipes:
            d = seg_seg(np.array([x, y, z0]), np.array([x, y, z1]), p["a"], p["b"]) - p["r"] - rad
            rec(name, kind, p["id"], d)
        for bx in boxes:
            rec(name, kind, bx["id"], box_dist(x, y, z0, z1, rad, bx))
        for a_, b_, uid in UP:
            d = seg_seg(np.array([x, y, z0]), np.array([x, y, z1]), a_, b_) - UPOLE[0] - rad
            rec(name, kind, uid, d)
        rec_power(name, kind, [np.array([x, y, z0]), np.array([x, y, z1])], rad)
    return out, dips_all, min(power, default=None)


def _bores(r):
    """Bore stretches of a run from its stored lengths: the run's bore length centered where it crosses pavement."""
    if r["bore_ft"] <= 0:
        return []
    _, pav = M.pavement()
    ln = LineString(r["xy"])
    from network import paved_parts
    return paved_parts(ln)


def main():
    sys.path.insert(0, str(HERE))
    lay = json.loads((OUT / "layout_final.json").read_text())
    net = json.loads((OUT / "network.json").read_text())
    before, _, _ = check(lay, json.loads(json.dumps(net)), adjust=False)
    after, dips, power = check(lay, net, adjust=True)
    (OUT / "network.json").write_text(json.dumps(net, indent=1))
    res = {"criterion_ft": CLEAR, "before": before, "after": after, "conduit_dips": dips}
    if power:
        res["closest_to_underground_power"] = dict(zip(("clearance_ft", "element", "with"), power))
    (OUT / "clash.json").write_text(json.dumps(res, indent=1))
    print(f"before profile fix: {len(before)} ({sum(c['type'] == 'hard' for c in before)} hard)")
    for c in before:
        print("  ", c)
    print(f"after: {len(after)}")
    for c in after:
        print("  ", c)
    for d in dips:
        print("  dip", d)
    if power:
        print(f"closest to the underground power section: {power[1]}, {power[0]:.2f} ft from {power[2]}")


if __name__ == "__main__":
    main()
