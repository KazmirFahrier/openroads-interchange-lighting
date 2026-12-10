"""2D plan graphics for the lighting and ITS plan sheets (US survey feet, NAD83 New York West), and the windows
of the plan sheets.

Writes ord/json/plan.json for py/build_plan.py, which draws two 2D design models in SR917_CR45_Lighting.dgn:
  "Lighting Plan"      roadway edges, baselines with 100 ft ticks, bridges, existing utilities, and the
                       proposed lighting and ITS work, with symbols sized to read at 1 in. = 50 ft
  "Existing Contours"  2 ft contours of the LiDAR ground (the DEM the OpenRoads terrain model was built from)
and one named boundary per plan window (a rotated rectangle in the plan model; py/build_sheets.py clips each
plan sheet's references to its window at the window's scale and rotation).

Sources: roadway edges from src/model.py (the alignments and sections the corridors were built from); existing
features from the existing-features model elements (json/model.json); poles, pull boxes, conduit runs, bores,
services, camera and fiber from calcs/out/layout_final.json and network.json, the data the 3D model came from.
Labels are not in the plan model: sheets_json.py places them on each sheet, reading left to right.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from shapely import affinity
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.ops import linemerge, substring, unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "calcs"))
import dem  # noqa: E402
import model as M  # noqa: E402
import network as N  # noqa: E402

OUT = ROOT / "ord" / "json"
SCALE = 50.0                                  # ft per plotted inch
VIEW = (1.75, 3.35, 33.25, 21.25)             # plan viewport on the 34 x 22 in. sheet: x0, y0, x1, y1
VIEW_W, VIEW_H = VIEW[2] - VIEW[0], VIEW[3] - VIEW[1]
VIEW_C = ((VIEW[0] + VIEW[2]) / 2, (VIEW[1] + VIEW[3]) / 2)

LEVELS = {   # name: (color, weight, line style number or custom style name, description)
    "PL-Road-Shoulder": (0, 2, 0, "Edge of paved shoulder"),
    "PL-Road-EOTW": (0, 0, 0, "Edge of traveled way"),
    "PL-Road-Hidden": (0, 0, 2, "CR 45 edges under the bridges"),
    "PL-Road-Baseline": (0, 0, 4, "Alignment baselines"),
    "PL-Road-Station": (0, 0, 0, "Baseline station ticks, every 100 ft"),
    "PL-Bridge": (0, 2, 0, "Existing bridge decks"),
    "PL-Bridge-Girder": (9, 0, 2, "Existing girders, under the deck"),
    "PL-Exist-Contour": (9, 0, 0, "Existing ground, 2 ft contours (LiDAR)"),
    "PL-Exist-Contour-10": (8, 0, 0, "Existing ground, 10 ft contours (LiDAR)"),
    "PL-Exist-Drainage": (8, 1, 0, "Existing drainage pipes and structures"),
    "PL-Exist-Power": (8, 1, 3, "Existing overhead power line (assumed)"),
    "PL-Exist-Power-UG": (8, 1, 2, "Existing underground power section (assumed)"),
    "PL-Exist-Pole": (8, 1, 0, "Existing utility poles (assumed)"),
    "PL-Exist-Fiber": (8, 1, 0, "Existing county fiber pull box (assumed)"),
    "PL-Ltg-Pole": (6, 2, 0, "Light standards"),
    "PL-Ltg-Luminaire": (6, 2, 0, "Davit arms and luminaires"),
    "PL-Ltg-Underdeck": (6, 2, 2, "Underdeck luminaires"),
    "PL-Ltg-PullBox": (6, 1, 0, "Lighting pull boxes (670.3006)"),
    "PL-Ltg-Conduit": (6, 1, "NYS Lighting Conduit", "Lighting conduit in trench"),
    "PL-Ltg-Bore": (6, 4, 0, "Lighting conduit, trenchless crossing"),
    "PL-Ltg-Structure": (6, 1, 2, "Conduit on structure (670.2002)"),
    "PL-Ltg-Service": (6, 2, 0, "Electric services"),
    "PL-ITS-Camera": (5, 2, 0, "CCTV camera pole"),
    "PL-ITS-Fiber": (5, 1, "NYS Fiber Conduit", "Fiber conduit"),
    "PL-ITS-Handhole": (5, 1, 0, "Fiber handholes"),
    "PL-Boundary": (3, 0, 3, "Named boundaries of the plan sheets"),
}
LINESTYLES = {   # plotted inches: (dash, length) strokes; build_plan.py scales them by SCALE
    "NYS Lighting Conduit": [(True, 0.25), (False, 0.06), (True, 0.06), (False, 0.06)],
    "NYS Fiber Conduit": [(True, 0.25), (False, 0.06), (True, 0.06), (False, 0.06), (True, 0.06), (False, 0.06)],
}

# Plan windows: number, title, rotation (world bearing that reads left to right), the items they are for
WINDOWS = [
    {"n": 4, "name": "Sheet 04 - South Gores and CCTV", "short": "SOUTH GORES A AND D, CCTV-1",
     "items": "L1 L2 L5 L6 L7 L8 L16 L24 L25 L26 L27 CCTV-1".split(), "align": "SR917_NB", "fiber": "ramp"},
    {"n": 5, "name": "Sheet 05 - CR 45 and Ramp Terminals", "short": "CR 45, RAMP TERMINALS AND SERVICES",
     "items": "L9 L10 L22 L23 L28 L29 L30 L31 L32 L33 U1 U2 SVC-W SVC-E".split(), "align": "CR45"},
    {"n": 6, "name": "Sheet 06 - North Gores", "short": "NORTH GORES B AND C",
     "items": "L3 L4 L11 L12 L13 L14 L15 L17 L18 L19 L20 L21".split(), "align": "SR917_NB"},
]
FIBER_STRIP = {"name": "Sheet 10 - Fiber Conduit CR 45", "s0": 2500.0, "s1": 3520.0, "h": 2.6}   # strip plan, CR 45 stations


def r3(v):
    return round(float(v), 3)


class Plan:
    def __init__(self):
        self.el, self.contours = [], []

    def add(self, t, lv, **kw):
        self.el.append(dict(t=t, lv=lv, **kw))

    def lstr(self, pts, lv, model=None, tag=None):
        pts = [(float(x), float(y)) for x, y in pts]
        q = [pts[0]]
        for p in pts[1:]:
            if math.dist(p, q[-1]) > 0.01:
                q.append(p)
        if len(q) < 2:
            return
        for k in range(0, len(q) - 1, 3999):                  # MicroStation line strings hold 5,000 vertices
            seg = q[k:k + 4000]
            d = {"t": "line" if len(seg) == 2 else "lstr", "lv": lv, "p": [[r3(x), r3(y)] for x, y in seg]}
            if tag:
                d["tag"] = tag
            (self.contours if model == "contours" else self.el).append(d)

    def shape(self, pts, lv, tag=None):
        d = {"t": "shape", "lv": lv, "p": [[r3(x), r3(y)] for x, y in pts]}
        if tag:
            d["tag"] = tag
        self.el.append(d)

    def circle(self, c, r, lv, tag=None):
        d = {"t": "circle", "lv": lv, "c": [r3(c[0]), r3(c[1])], "r": r}
        if tag:
            d["tag"] = tag
        self.el.append(d)

    def rect(self, c, length, width, ux, uy, lv, tag=None):
        n = math.hypot(ux, uy) or 1.0
        ux, uy = ux / n, uy / n
        vx, vy = -uy, ux
        a, b = length / 2, width / 2
        self.shape([(c[0] + sa * a * ux + sb * b * vx, c[1] + sa * a * uy + sb * b * vy)
                    for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))], lv, tag)


def parts(g):
    if g.is_empty:
        return []
    if g.geom_type == "LineString":
        return [g]
    if hasattr(g, "geoms"):
        return [p for q in g.geoms for p in parts(q)]
    return []


def rings(poly):
    out = []
    for p in getattr(poly, "geoms", [poly]):
        out.append(LineString(p.exterior.coords))
        out += [LineString(i.coords) for i in p.interiors]
    return out


def direction(align, sta):
    a = M.aligns()[align]
    p0, p1 = np.array(a.xy(max(0.0, sta - 2))), np.array(a.xy(min(a.length, sta + 2)))
    d = p1 - p0
    return d / np.linalg.norm(d)


def near_dir(x, y):
    """Direction of the nearest alignment at the point (for nodes without an alignment of their own)."""
    best = None
    for k, a in M.aligns().items():
        s, o = a.station_offset(x, y)
        if 0 <= s <= a.length and (best is None or abs(o) < best[0]):
            best = (abs(o), k, s)
    return direction(best[1], best[2])


def bearing(align, sta):
    d = direction(align, sta)
    return math.degrees(math.atan2(d[1], d[0]))


def decks():
    """Slab outline and girder footprints of each existing bridge (from the existing-features model)."""
    m = json.loads((OUT / "model.json").read_text())
    out = []
    for e in m["files"]["existing"]:
        if e["id"].startswith("EX-DECK"):
            pr = [Polygon(p["poly"]) for p in e["prims"] if p["t"] == "prism"]
            out.append({"id": e["id"], "slab": pr[0], "girders": pr[1:]})
    return out


def roadway(P, dk):
    """Edges: mainline and ramps continuous; ramp ends stop at the CR 45 edge; CR 45 edges break at the ramp
    openings and are hidden (dashed) under the bridge decks."""
    A = M.aligns()
    deck = unary_union([d["slab"] for d in dk])
    # no edge across the road where an alignment ends (the roads go on past the project)
    caps = unary_union([LineString([A[k].xy(sx, A[k].sec["shoulders"][0] - 2), A[k].xy(sx, A[k].sec["shoulders"][1] + 2)]).buffer(0.4)
                        for k in ("SR917_NB", "SR917_SB", "CR45") for sx in (0.0, A[k].length)])
    for key, lv in (("shoulders", "PL-Road-Shoulder"), ("lanes", "PL-Road-EOTW")):
        S = {k: a.strip(*a.sec[key]) for k, a in A.items()}
        main = unary_union([S["SR917_NB"], S["SR917_SB"]])
        ramps = unary_union([S[k] for k in S if k.startswith("RAMP")])
        cr = S["CR45"]
        upper = unary_union([main, ramps])
        cut = cr.buffer(-0.05).difference(main.buffer(0.5))
        for ln in rings(upper):
            for g in parts(linemerge(parts(ln.difference(cut).difference(caps)))):
                if g.length > 1.0:
                    P.lstr(g.coords, lv)
        for ln in rings(cr):
            r = ln.difference(ramps.buffer(-0.05)).difference(caps)
            for g in parts(linemerge(parts(r.difference(deck)))):
                if g.length > 1.0:
                    P.lstr(g.coords, lv)
            for g in parts(linemerge(parts(r.intersection(deck)))):
                if g.length > 1.0:
                    P.lstr(g.coords, "PL-Road-Hidden")
    ticks = []
    for k, a in A.items():
        P.lstr(a.edge(0.0), "PL-Road-Baseline", tag=f"BL:{k}")
        for s in range(0, int(a.length) + 1, 100):
            c, u = np.array(a.xy(s)), direction(k, s)
            n = np.array([u[1], -u[0]])
            P.lstr([c - 4 * n, c + 4 * n], "PL-Road-Station")
            ticks.append({"align": k, "sta": s, "x": r3(c[0]), "y": r3(c[1])})
    for d in dk:
        P.shape(list(d["slab"].exterior.coords)[:-1], "PL-Bridge", tag=d["id"])
        for g in d["girders"]:
            r = g.minimum_rotated_rectangle
            c = list(r.exterior.coords)
            e = [(math.dist(c[i], c[i + 1]), i) for i in range(4)]
            _, i = min(e)                               # short edge: the girder runs between the two short edges
            m1 = ((c[i][0] + c[i + 1][0]) / 2, (c[i][1] + c[i + 1][1]) / 2)
            j = (i + 2) % 4
            m2 = ((c[j][0] + c[j + 1][0]) / 2, (c[j][1] + c[j + 1][1]) / 2)
            P.lstr([m1, m2], "PL-Bridge-Girder")
    return ticks


def existing(P):
    m = json.loads((OUT / "model.json").read_text())
    feats = []
    for e in m["files"]["existing"]:
        lvl, eid = e["level"], e["id"]
        for p in e["prims"]:
            if p["t"] == "box":
                L, W = p["size"][0], p["size"][1]
                ux, uy = p["u"][0], p["u"][1]
                lv = "PL-Exist-Fiber" if lvl == "X-Fiber" else "PL-Exist-Drainage"
                P.rect(p["c"][:2], max(L, 3.0), max(W, 2.0), ux, uy, lv, tag=eid)
                feats.append({"id": eid, "kind": "fiber_pb" if lvl == "X-Fiber" else "structure", "x": p["c"][0], "y": p["c"][1]})
            elif p["t"] == "cone" and lvl == "X-Drainage":            # pipe: outline at its outside radius
                a, b, r = np.array(p["a"][:2]), np.array(p["b"][:2]), p["ra"]
                u = (b - a) / np.linalg.norm(b - a)
                n = np.array([-u[1], u[0]])
                P.lstr([a + r * n, b + r * n], "PL-Exist-Drainage", tag=eid)
                P.lstr([a - r * n, b - r * n], "PL-Exist-Drainage", tag=eid)
                c = (a + b) / 2
                feats.append({"id": eid, "kind": "pipe", "x": c[0], "y": c[1], "ux": u[0], "uy": u[1], "type": p.get("type")})
            elif p["t"] in ("cyl", "cone") and lvl == "X-Power-OH":    # utility pole: plan symbol 1.5 ft radius
                P.circle(p["a"][:2], 1.5, "PL-Exist-Pole", tag=eid)
                feats.append({"id": eid, "kind": "upole", "x": p["a"][0], "y": p["a"][1]})
            elif p["t"] == "lstr" and lvl == "X-Power-OH":
                P.lstr([q[:2] for q in p["p"]], "PL-Exist-Power", tag=eid)
            elif p["t"] == "pipe" and lvl == "X-Power-OH":
                P.lstr([q[:2] for q in p["p"]], "PL-Exist-Power-UG", tag=eid)
    return feats


def proposed(P):
    A = M.aligns()
    lay = json.loads((ROOT / "calcs/out/layout_final.json").read_text())
    net = json.loads((ROOT / "calcs/out/network.json").read_text())
    for p in lay["poles"]:
        lum = (p["lum_x"], p["lum_y"])
        if p["kind"] == "pole":
            P.circle((p["x"], p["y"]), 2.5, "PL-Ltg-Pole", tag=p["id"])
            u = np.array(lum) - np.array((p["x"], p["y"]))
            u = u / np.linalg.norm(u)
            P.lstr([np.array((p["x"], p["y"])) + 2.5 * u, np.array(lum) - 3.5 * u], "PL-Ltg-Luminaire", tag=p["id"])
            P.rect(lum, 7.0, 3.5, u[0], u[1], "PL-Ltg-Luminaire", tag=p["id"])
        else:
            u = direction(p["align"], p["sta"])
            P.rect(lum, 6.0, 3.0, u[0], u[1], "PL-Ltg-Underdeck", tag=p["id"])
            P.lstr([np.array(lum) + 3 * u + 1.5 * np.array([-u[1], u[0]]), np.array(lum) - 3 * u - 1.5 * np.array([-u[1], u[0]])],
                   "PL-Ltg-Underdeck", tag=p["id"])
    for n in net["nodes"]:
        u = direction(n["align"], n["sta"]) if "align" in n else near_dir(n["x"], n["y"])
        if n["kind"] == "pullbox":
            P.rect((n["x"], n["y"]), 4.5, 4.5, u[0], u[1], "PL-Ltg-PullBox", tag=n["id"])
        elif n["kind"] == "service":
            P.rect((n["x"], n["y"]), 8.0, 5.0, u[0], u[1], "PL-Ltg-Service", tag=n["id"])
            v = np.array([-u[1], u[0]])
            c = np.array((n["x"], n["y"]))
            P.lstr([c - 4 * u - 2.5 * v, c + 4 * u + 2.5 * v], "PL-Ltg-Service", tag=n["id"])
    for r in net["runs"]:
        P.lstr(r["xy"], "PL-Ltg-Conduit", tag=f"RUN:{r['from']}:{r['to']}")
        ln = LineString(r["xy"])
        for s0, s1 in (N.paved_parts(ln) if r["bore_ft"] > 0 else []):
            P.lstr(substring(ln, s0, s1).coords, "PL-Ltg-Bore", tag=f"BORE:{r['from']}:{r['to']}")
    for st in net["structure"]:
        P.lstr([q[:2] for q in st["path"]], "PL-Ltg-Structure", tag=f"STR:{st['tag']}")
        for q in st.get("jb_xyz") or []:
            P.rect(q[:2], 2.0, 2.0, 1, 0, "PL-Ltg-Structure", tag=f"JB:{st['tag']}")
    cid, cal, csta, coff = N.CAMERA
    c = np.array(A[cal].xy(csta, coff))
    P.circle(c, 3.0, "PL-ITS-Camera", tag=cid)
    d = -direction(cal, csta)
    n_ = np.array([d[1], -d[0]])                        # toward the ramp (the camera sits right of Ramp A)
    toward = np.array(A[cal].xy(csta, 0.0)) - c
    if np.dot(n_, toward) < 0:
        n_ = -n_
    head = c + 7.0 * n_
    P.lstr([c + 3.0 * n_, head], "PL-ITS-Camera", tag=cid)
    P.shape([head + 2.2 * n_, head - 1.5 * n_ + 2.0 * d, head - 1.5 * n_ - 2.0 * d], "PL-ITS-Camera", tag=cid)
    P.lstr(net["fiber"]["xy"], "PL-ITS-Fiber", tag="FIBER")
    for k, h in enumerate(net["fiber"]["handholes"], 1):
        s, _ = A["CR45"].station_offset(*h)
        u = direction("CR45", s)
        P.rect(h, 6.0, 4.0, u[0], u[1], "PL-ITS-Handhole", tag=f"HH-{k}")
    return lay, net


def contours(P, box):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    z, x0, y0, c = dem.load()
    xs = x0 + (np.arange(z.shape[1]) + 0.5) * c
    ys = y0 + (np.arange(z.shape[0]) + 0.5) * c
    j0, j1 = np.searchsorted(xs, box[0]), np.searchsorted(xs, box[2])
    i0, i1 = np.searchsorted(ys, box[1]), np.searchsorted(ys, box[3])
    zz = z[i0:i1, j0:j1]
    lv = np.arange(math.floor(np.nanmin(zz) / 2) * 2, math.ceil(np.nanmax(zz) / 2) * 2 + 2, 2.0)
    cs = plt.contour(xs[j0:j1], ys[i0:i1], zz, levels=lv)
    n = 0
    for level, segs in zip(cs.levels, cs.allsegs):
        for seg in segs:
            if len(seg) < 3:
                continue
            g = LineString(seg).simplify(0.6)
            if g.length < 15:
                continue
            P.lstr(g.coords, "PL-Exist-Contour-10" if abs(level % 10) < 1e-6 else "PL-Exist-Contour", model="contours")
            n += 1
    plt.close("all")
    return n


def window(item_pts, align_key, sta, fiber=None):
    """Plan window: rotation from the bearing of the named alignment at sta (reading left to right with
    stationing), centered on the window's items (buffered for labels)."""
    rot = bearing(align_key, sta)
    g = MultiPoint(item_pts).buffer(60)
    if fiber is not None:
        g = unary_union([g, fiber.buffer(40)])
    r = affinity.rotate(g, -rot, origin=(0, 0))
    x0, y0, x1, y1 = r.bounds
    cu, cv = (x0 + x1) / 2, (y0 + y1) / 2
    a = math.radians(rot)
    cx, cy = cu * math.cos(a) - cv * math.sin(a), cu * math.sin(a) + cv * math.cos(a)
    return rot, (cx, cy), (x1 - x0, y1 - y0)


def corners(c, rot, w, h):
    a = math.radians(rot)
    ux, uy, vx, vy = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    return [(c[0] + su * w / 2 * ux + sv * h / 2 * vx, c[1] + su * w / 2 * uy + sv * h / 2 * vy)
            for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def build():
    P = Plan()
    dk = decks()
    ticks = roadway(P, dk)
    ex = existing(P)
    lay, net = proposed(P)
    A = M.aligns()
    pos = {p["id"]: (p["x"], p["y"]) for p in lay["poles"]}
    pos.update({n["id"]: (n["x"], n["y"]) for n in net["nodes"]})
    pos["CCTV-1"] = tuple(A[N.CAMERA[1]].xy(N.CAMERA[2], N.CAMERA[3]))
    fib = net["fiber"]["xy"]
    k = next(i for i in range(len(fib)) if A["RAMP_A"].station_offset(*fib[i])[0] > 640.0) - 1   # sheet 05 shows the rest
    wins = []
    for w in WINDOWS:
        pts = [pos[i] for i in w["items"]] + [pos["PB-" + i] for i in w["items"] if "PB-" + i in pos]
        cen = MultiPoint(pts).centroid
        sta = A[w["align"]].station_offset(cen.x, cen.y)[0]
        fiber = LineString(fib[:k + 1]) if w.get("fiber") == "ramp" else None
        rot, c, need = window(pts, w["align"], sta, fiber)
        W, H = VIEW_W * SCALE, VIEW_H * SCALE
        assert need[0] <= W and need[1] <= H, (w["name"], need)
        wins.append({**{kk: v for kk, v in w.items() if kk not in ("fiber",)}, "rot": round(rot, 4),
                     "center": [r3(c[0]), r3(c[1])], "size": [W, H], "need": [round(need[0]), round(need[1])],
                     "corners": [[r3(x), r3(y)] for x, y in corners(c, rot, W, H)]})
    cr = A["CR45"]
    s0, s1 = FIBER_STRIP["s0"], FIBER_STRIP["s1"]
    sm = (s0 + s1) / 2
    rot = bearing("CR45", sm)
    a, b = np.array(cr.xy(s0, 0.0)), np.array(cr.xy(s1, 0.0))
    c = (a + b) / 2 + np.array([math.sin(math.radians(rot)), -math.cos(math.radians(rot))]) * 10.0   # 10 ft right
    W, H = (s1 - s0) + 10.0, FIBER_STRIP["h"] * SCALE
    strip = {"name": FIBER_STRIP["name"], "rot": round(rot, 4), "center": [r3(c[0]), r3(c[1])], "size": [W, H],
             "corners": [[r3(x), r3(y)] for x, y in corners(c, rot, W, H)], "s0": s0, "s1": s1}
    for w in wins + [strip]:
        P.shape(w["corners"], "PL-Boundary", tag="NB:" + w["name"])
    allc = [q for w in wins + [strip] for q in w["corners"]]
    xs, ys = [q[0] for q in allc], [q[1] for q in allc]
    nc = contours(P, (min(xs) - 100, min(ys) - 100, max(xs) + 100, max(ys) + 100))
    out = {"levels": LEVELS, "linestyles": LINESTYLES, "scale": SCALE, "elements": P.el, "contours": P.contours,
           "windows": wins, "strip": strip, "ticks": ticks, "existing": ex}
    (OUT / "plan.json").write_text(json.dumps(out))
    print("plan elements", len(P.el), "contour strings", len(P.contours), f"({nc} contours)")
    for w in wins:
        print(w["name"], "rot", w["rot"], "need", w["need"], "of", [round(v) for v in w["size"]])
    print(strip["name"], "rot", strip["rot"], [round(v) for v in strip["size"]])
    return out


if __name__ == "__main__":
    build()
