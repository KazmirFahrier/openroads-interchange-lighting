"""Export the design to JSON files that the OpenRoads Designer build scripts (ord/py) read inside ORD.

  ord/json/terrain.json   existing ground from the LiDAR DEM: grid points and the hull (project boundary)
  ord/json/geometry.json  the seven alignments (tangents and circular curves) with their profiles
  ord/json/model.json     every 3D element of the existing utilities and the proposed lighting and ITS work,
                          with its level and the pay items it carries (from calcs/quantities.py's ledger, so the
                          model's quantities add up to calcs/out/quantities.csv)

All coordinates are NAD83 / New York West (ftUS), EPSG 2262, elevations NAVD88 ft (US survey feet throughout).
Run: python ord/export_ord.py [terrain|geometry|model ...]   (no argument: all three)
"""
from __future__ import annotations

import json
import pathlib
import sys

import numpy as np
from shapely.geometry import LineString

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "calcs"))
import dem  # noqa: E402
import landxml as LX  # noqa: E402
import model as M  # noqa: E402
import clash as C  # noqa: E402
import lighting as LT  # noqa: E402
import network as N  # noqa: E402
import quantities as Q  # noqa: E402

OUT = ROOT / "ord" / "json"
NAME = LX.NAME
FEATURE = {"SR917_NB": "Geom_Baseline", "SR917_SB": "Geom_Baseline", "CR45": "Geom_Baseline",
           "RAMP_A": "Geom_Baseline_Ramp", "RAMP_B": "Geom_Baseline_Ramp", "RAMP_C": "Geom_Baseline_Ramp",
           "RAMP_D": "Geom_Baseline_Ramp"}


def r2(v):
    return [round(float(c), 3) for c in v]


def terrain():
    X, Y, Z, F = LX.surface()
    bnd = LX.boundary()
    hx, hy = np.array(bnd.exterior.coords).T
    hz = np.asarray(dem.sample(hx, hy)).ravel()
    pts = np.c_[X, Y, Z]
    return {"name": "EG LiDAR", "source": "NYS GIS Program Office LiDAR DEM (bare earth), sampled on a "
            f"{LX.GRID_FT:g} ft grid inside the project boundary (alignments buffered {LX.BUFFER_FT:g} ft)",
            "points": [[round(float(x), 2), round(float(y), 2), round(float(z), 3)] for x, y, z in pts],
            "hull": [[round(float(x), 2), round(float(y), 2), round(float(z), 3)] for x, y, z in zip(hx, hy, hz)],
            "triangles_in_landxml": int(len(F))}


def geometry():
    A = M.aligns()
    out = []
    for k, a in A.items():
        els = []
        for e in a.h.elements:
            if e["type"] == "line":
                els.append({"type": "line", "start": r2(e["start"]), "end": r2(e["end"]), "length": round(e["length"], 4)})
            else:
                els.append({"type": "arc", "start": r2(e["start"]), "end": r2(e["end"]), "center": r2(e["center"]),
                            "radius": float(e["radius"]), "rot": e["rot"], "length": round(e["length"], 4)})
        v = [[float(s), float(z)] for s, z in a.v]
        vc = [float(x or 0.0) for x in a.vc]
        # prof_eval holds the end grades flat beyond the first and last VPI: make that explicit so the ORD profile
        # covers the whole alignment
        if v[0][0] > 0.01:
            v.insert(0, [0.0, v[0][1]]); vc.insert(0, 0.0)
        if v[-1][0] < a.length - 0.01:
            v.append([round(a.length, 4), v[-1][1]]); vc.append(0.0)
        # check: the ORD profile rebuilt from these VPIs equals the model's profile
        ss = np.linspace(0, a.length, 200)
        mine = np.array([_prof(v, vc, s) for s in ss])
        ref = np.array([a.z(s) for s in ss])
        assert np.abs(mine - ref).max() < 0.005, (k, np.abs(mine - ref).max())
        out.append({"key": k, "name": NAME[k], "description": M.NAMES[k], "feature": FEATURE[k],
                    "length": round(a.length, 4), "elements": els, "vpis": v, "vcurves": vc,
                    "section": a.sec, "start_station": 0.0})
    return {"alignments": out}


def _prof(v, vc, s):
    """Elevation at s of a profile of VPIs with symmetric parabolic curves at the interior VPIs (vc[j-1] at v[j])."""
    v = np.asarray(v, float)
    z = float(np.interp(s, v[:, 0], v[:, 1]))
    for j in range(1, len(v) - 1):
        L = vc[j - 1]
        if L <= 0:
            continue
        s0, s1 = v[j, 0] - L / 2, v[j, 0] + L / 2
        if s0 <= s <= s1:
            g0 = (v[j, 1] - v[j - 1, 1]) / (v[j, 0] - v[j - 1, 0])
            g1 = (v[j + 1, 1] - v[j, 1]) / (v[j + 1, 0] - v[j, 0])
            x = s - s0
            z = v[j, 1] - g0 * L / 2 + g0 * x + (g1 - g0) / (2 * L) * x * x
    return z



# ---------------------------------------------------------------------------------------------------------------
# 3D model: proposed lighting and ITS (with pay items) and the existing features it has to clear
# ---------------------------------------------------------------------------------------------------------------
LEVELS = {   # name: (color index in the default color table, weight, description)
    "E-Ltg-Foundation": (8, 1, "Proposed light standard foundations"),
    "E-Ltg-TBase": (9, 1, "Proposed breakaway transformer bases"),
    "E-Ltg-Pole": (9, 2, "Proposed Type S light standards and davit arms"),
    "E-Ltg-Luminaire": (4, 2, "Proposed LED luminaires (pole and underdeck)"),
    "E-Ltg-Conduit": (6, 1, "Proposed lighting conduit: trenched 2 in. PVC and 3 in. HDPE bores"),
    "E-Ltg-Riser": (6, 1, "Proposed conduit risers into pole bases, cabinets and abutments"),
    "E-Ltg-Structure": (6, 1, "Proposed conduit and junction boxes on the bridges"),
    "E-Ltg-PullBox": (3, 1, "Proposed pull boxes"),
    "E-Ltg-Service": (1, 2, "Proposed service cabinets and foundations"),
    "E-ITS-Camera": (5, 2, "Proposed CCTV camera, camera pole and field equipment"),
    "E-ITS-Fiber": (5, 1, "Proposed fiber conduit, handholes and splice"),
    "X-Drainage": (8, 1, "Existing drainage structures and pipes"),
    "X-Power-OH": (12, 1, "Existing overhead 120/240 V line, poles and underground section (assumed)"),
    "X-Bridge": (14, 1, "Existing SR 917 bridges over CR 45 (assumed slab and girders)"),
    "X-Fiber": (13, 1, "Existing county fiber pull box (assumed)"),
}
D_PVC, D_HDPE, D_RGS = 2.375 / 12, 3.5 / 12, 1.315 / 12     # conduit outside diameters, ft
GIRDERS = (-14.5, -2.83, 8.83, 20.5)   # assumed girder lines of both SR 917 decks, offset from the trace, ft
GIRDER_W, SLAB_T = 1.5, 0.75          # assumed girder width and deck slab thickness, ft


def _pt(v):
    return [round(float(c), 3) for c in v]


def cyl(a, b, r):
    return {"t": "cone", "a": _pt(a), "b": _pt(b), "ra": r, "rb": r}


def cone(a, b, ra, rb):
    return {"t": "cone", "a": _pt(a), "b": _pt(b), "ra": ra, "rb": rb}


def box(center_bottom, size, u=(1.0, 0.0)):
    """Box standing on center_bottom (x, y, z of the middle of its bottom face), size (along u, across, height)."""
    n = float(np.hypot(*u))
    return {"t": "box", "c": _pt(center_bottom), "size": [round(float(v), 4) for v in size],
            "u": [float(u[0]) / n, float(u[1]) / n]}


def pipe(points, d):
    return {"t": "pipe", "p": [_pt(p) for p in points], "r": round(d / 2, 5)}


def rdp(P, tol):
    """Douglas-Peucker on a 3D polyline (keeps the ends)."""
    P = np.asarray(P, float)
    if len(P) < 3:
        return P
    a, b = P[0], P[-1]
    ab = b - a
    L = np.linalg.norm(ab)
    if L < 1e-9:
        d = np.linalg.norm(P - a, axis=1)
    else:
        d = np.linalg.norm(np.cross(P - a, ab / L), axis=1)
    i = int(np.argmax(d))
    if d[i] <= tol:
        return np.vstack([a, b])
    return np.vstack([rdp(P[:i + 1], tol)[:-1], rdp(P[i:], tol)])


def run_path(xy, z):
    """The 3D conduit centreline the clash check used: the 2D route sampled as in clash.profile, with its z."""
    ln = LineString(xy)
    n = max(2, int(ln.length / 2) + 1)
    assert n == len(z), (n, len(z))
    ss = np.linspace(0, ln.length, n)
    P = np.array([[ln.interpolate(t).x, ln.interpolate(t).y] for t in ss])
    return ss, np.c_[P, np.asarray(z, float)]


def conduit_prims(xy, z, bores):
    """Trenched 2 in. PVC and bored 3 in. HDPE pieces of a run, each simplified to 0.05 ft."""
    ss, P = run_path(xy, z)
    inb = np.zeros(len(ss), bool)
    for s0, s1 in bores:
        inb |= (ss >= s0 - 1e-6) & (ss <= s1 + 1e-6)
    prims, i = [], 0
    while i < len(ss) - 1:
        j = i + 1
        while j < len(ss) - 1 and inb[j] == inb[i] and inb[j + 1] == inb[i]:
            j += 1
        seg = P[i:j + 1]
        prims.append(pipe(rdp(seg, 0.05), D_HDPE if inb[i] and inb[min(j, len(ss) - 1)] else D_PVC))
        i = j
    return prims


def station(s):
    return f"{int(s // 100)}+{s % 100:05.2f}"


def asset(eid, kind, desc, **kw):
    d = {"AssetId": eid, "AssetType": kind, "Description": desc}
    d.update({k: str(v) for k, v in kw.items() if v is not None})
    return d


def model():
    lay = json.loads((ROOT / "calcs" / "out" / "layout_final.json").read_text())
    net = json.loads((ROOT / "calcs" / "out" / "network.json").read_text())
    A = M.aligns()
    led = {e["id"]: e for e in Q.ledger()}
    used = set()
    prop, exist = [], []
    circuit_of = {}
    for c in net["circuits"] + [net["camera_circuit"]]:
        for m in c["members"]:
            circuit_of[m] = c["id"]
        for pb in c.get("load_pullboxes", []):
            circuit_of.setdefault(pb, c["id"])

    def el(eid, level, prims, props, file="lighting"):
        items = []
        if file == "lighting":
            e = led[eid]
            used.add(eid)
            items = [[k, Q.ITEMS[k][0], Q.ITEMS[k][1], round(v, 4)] for k, v in sorted(e["items"].items())]
        rec = {"id": eid, "level": level, "prims": prims, "items": items, "props": props}
        (prop if file == "lighting" else exist).append(rec)

    def tangent(al, s):
        a = A[al]
        p0, p1 = a.xy(max(s - 1, 0)), a.xy(min(s + 1, a.length))
        return p1 - p0

    # light standards: foundation, breakaway base, shaft and davit, luminaire
    for p in lay["poles"]:
        if p.get("kind", "pole") != "pole":
            continue
        i, x, y = p["id"], p["x"], p["y"]
        ft, sb = p["foundation_top"], p["shaft_base"]
        top = sb + p["pole_len"]
        u = np.array([p["lum_x"] - x, p["lum_y"] - y])
        reach = float(np.hypot(*u))
        u = u / reach
        R = LT.ARM_RISE
        assert abs(top + R - p["lum_z"]) < 0.01 and abs(reach - LT.ARM_REACH) < 0.05, i
        a, sta, off = p["align"], p["sta"], p["off"]
        kw = dict(Alignment=M.NAMES[a], Station=station(sta), Offset=f"{off:+.1f}", Circuit=circuit_of.get(i))
        el(f"FD-{i}", "E-Ltg-Foundation", [cyl((x, y, ft - C.FOUND_POLE[1]), (x, y, ft), C.FOUND_POLE[0])],
           asset(f"FD-{i}", "Foundation", "Light standard foundation, 24 in. x 8 ft", **kw))
        el(f"TB-{i}", "E-Ltg-TBase", [box((x, y, ft), (1.25, 1.25, LT.T_BASE), u)],
           asset(f"TB-{i}", "Transformer base", "Breakaway aluminum transformer base, 17 in.", **kw))
        c0 = (x + u[0] * R, y + u[1] * R, top)
        el(f"LS-{i}", "E-Ltg-Pole",
           [cone((x, y, sb), (x, y, top), 4 / 12, 2.25 / 12),
            {"t": "torus", "c": _pt(c0), "vx": [-float(u[0]), -float(u[1]), 0.0], "vy": [0.0, 0.0, 1.0],
             "R": R, "r": 1.5 / 12, "sweep": 90.0},
            cyl((x + u[0] * R, y + u[1] * R, top + R), (x + u[0] * (reach - 1.0), y + u[1] * (reach - 1.0), top + R), 1.5 / 12)],
           asset(f"LS-{i}", "Light standard", f"Type S aluminum light standard, {p['pole_len']:.1f} ft shaft, "
                 f"{LT.ARM_REACH + 0.75:.2f} ft davit", MountingHeight=f"{p['mh']:.1f}", PoleLength=f"{p['pole_len']:.1f}", **kw))
        el(f"LUM-{i}", "E-Ltg-Luminaire", [box((p["lum_x"], p["lum_y"], p["lum_z"] - 0.25), (2.5, 1.3, 0.5), u)],
           asset(f"LUM-{i}", "Luminaire", LT.LUM[p["lum"]][1] if p["lum"] in LT.LUM else p["lum"],
                 MountingHeight=f"{p['mh']:.1f}", **kw))
    # underdeck luminaires, structure conduit and junction boxes
    for p in lay["poles"]:
        if p.get("kind") != "underdeck":
            continue
        u = tangent("CR45", p["sta"])
        dal = LT.deck_info()[p["deck_index"]][0]
        su, sv = A[dal].station_offset(p["lum_x"], p["lum_y"])
        g = min(GIRDERS, key=lambda g_: abs(g_ - sv))
        face = g + (GIRDER_W / 2 if sv > g else -GIRDER_W / 2)
        zb = p["lum_z"] + 0.25 + 1 / 12
        bracket = cyl((*A[dal].xy(su, sv), zb), (*A[dal].xy(su, face), zb), 1 / 12)
        el(f"UD-{p['id']}", "E-Ltg-Luminaire", [box((p["lum_x"], p["lum_y"], p["lum_z"] - 0.25), (1.5, 1.0, 0.5), u),
                                                bracket],
           asset(f"UD-{p['id']}", "Underdeck luminaire", LT.LUM[p["lum"]][1] if p["lum"] in LT.LUM else p["lum"],
                 Alignment="CR 45", Station=station(p["sta"]), Offset=f"{p['off']:+.1f}", Circuit=circuit_of.get(p["id"]),
                 Deck=p.get("deck")))
    for st in net["structure"]:
        path = np.array(st["path"], float)
        el(f"SC-{st['tag']}", "E-Ltg-Structure", [pipe(path, D_RGS)],
           asset(f"SC-{st['tag']}", "Structure conduit", f"1 in. galvanized steel conduit on the {st['deck']}",
                 Length=f"{st['structure_ft']:.1f}", Circuit=circuit_of.get(st["luminaires"][0])))
        for k, (jx, jy, jz) in enumerate(st["jb_xyz"]):
            el(f"JB-{st['tag']}-{k + 1}", "E-Ltg-Structure", [box((jx, jy, jz - 1 / 6), (0.5, 0.5, 1 / 3))],
               asset(f"JB-{st['tag']}-{k + 1}", "Junction box", "NEMA 4 junction box, 6 x 6 x 4 in.", Deck=st["deck"]))
    # conduit runs and risers
    nodes = {n["id"]: n for n in net["nodes"]}
    for r in net["runs"]:
        rid = f"RUN-{r['from']}-{r['to']}"
        el(rid, "E-Ltg-Conduit", conduit_prims(r["xy"], r["z"], C._bores(r)),
           asset(rid, "Conduit run", f"{r['conduit']} in. conduit, {', '.join(r['conductors'])}",
                 From=r["from"], To=r["to"], Circuit=" ".join(r["circuits"]), Length=f"{r['length_ft']:.1f}",
                 Fill=f"{r['fill_pct']}%"))
    poles = {p["id"]: p for p in lay["poles"]}
    cid, cal, cs, co = N.CAMERA
    cxy = A[cal].xy(cs, co)
    cg = M.ground(*cxy)
    ctop = cg + LT.REVEAL
    for rid in [k for k in led if k.startswith("RSR-")]:
        node = rid[4:]
        n = nodes[node]
        g = n["ground"]
        zc = g - C.COVER - C.OD / 2
        if node.startswith("PB-L"):
            p = poles[node[3:]]
            pts = [(n["x"], n["y"], zc), (p["x"], p["y"], zc), (p["x"], p["y"], p["foundation_top"])]
        elif node == f"PB-{cid}":
            pts = [(n["x"], n["y"], zc), (cxy[0], cxy[1], zc), (cxy[0], cxy[1], ctop)]
        elif n["kind"] == "service":
            pts = [(n["x"], n["y"], zc), (n["x"], n["y"], g + 4 / 12)]
        else:                                                   # structure toe pull box to the abutment
            st = [s for s in net["structure"] if f"PB-{s['tag']}" == node][0]
            tx, ty, tz = st["path"][-1]
            pts = [(n["x"], n["y"], zc), (tx, ty, zc), (tx, ty, tz)]
        el(rid, "E-Ltg-Riser", [pipe(pts, D_PVC)],
           asset(rid, "Riser", f"2 in. conduit riser from {node}", Node=node, Circuit=circuit_of.get(node)))
    for n in net["nodes"]:
        if n["kind"] != "pullbox":
            continue
        u = tangent(n["align"], n["sta"]) if n.get("align") in A else (1.0, 0.0)
        el(n["id"], "E-Ltg-PullBox", [box((n["x"], n["y"], n["ground"] - C.PB[2]), C.PB, u)],
           asset(n["id"], "Pull box", "Lighting pull box, 5 to 7.5 cu ft", Alignment=M.NAMES.get(n.get("align")),
                 Station=station(n["sta"]) if n.get("sta") is not None else None,
                 Offset=f"{n['off']:+.1f}" if n.get("off") is not None else None))
    # services
    for s in net["services"]:
        n = nodes[s["id"]]
        g = n["ground"]
        u = tangent(s["align"], s["sta"])
        el(s["id"], "E-Ltg-Service", [box((n["x"], n["y"], g + 4 / 12), (2.5, 1.5, 4.5), u)],
           asset(s["id"], "Service cabinet", f"120/240 V service cabinet, main {s['main_breaker']}, photocell",
                 Alignment="CR 45", Station=station(s["sta"]), Offset=f"{s['off']:+.1f}",
                 Circuit=" ".join(s["branch_circuits"] + (["E-CAM"] if s["id"] == net["camera_circuit"]["service"] else []))))
        sid = s["id"].replace("SVC", "SVCF", 1)
        el(sid, "E-Ltg-Service", [box((n["x"], n["y"], g + 4 / 12 - C.SVC_PAD[2]), C.SVC_PAD, u)],
           asset(sid, "Service foundation", "Service cabinet foundation, 4 x 3 x 3 ft"))
    # camera: pole on its foundation with the field cabinet, dome camera on a 3 ft mast arm toward the ramp
    toward = np.array(A[cal].xy(cs, 0.0)) - np.array(cxy)
    toward = toward / np.hypot(*toward)
    ptop = ctop + Q.CAMERA_POLE_FT
    cx, cy = cxy
    el("CAMP", "E-ITS-Camera",
       [cyl((cx, cy, ctop - C.FOUND_CAM[1]), (cx, cy, ctop), C.FOUND_CAM[0]),
        cone((cx, cy, ctop), (cx, cy, ptop), 6 / 12, 3 / 12),
        box((cx - toward[0] * 0.95, cy - toward[1] * 0.95, ctop + 4.0), (1.25, 2.0, 3.0), toward),
        cyl((cx, cy, ptop - 1.0), (cx + toward[0] * 3.0, cy + toward[1] * 3.0, ptop - 1.0), 1.5 / 12)],
       asset("CAMP", "Camera pole", "40 ft CCTV camera pole on a 36 in. x 14 ft foundation, field cabinet",
             Alignment="Ramp A", Station=station(cs), Offset=f"{co:+.1f}", Circuit="E-CAM"))
    el("CAM", "E-ITS-Camera", [{"t": "sphere", "c": _pt((cx + toward[0] * 3.0, cy + toward[1] * 3.0, ptop - 1.5)), "r": 0.4}],
       asset("CAM", "CCTV camera", "IP network dome camera", Alignment="Ramp A", Station=station(cs), Offset=f"{co:+.1f}"))
    # fiber
    f = net["fiber"]
    el("FIB", "E-ITS-Fiber", conduit_prims(f["xy"], f["z"], f["bores"]),
       asset("FIB", "Fiber conduit", "2 in. conduit with 12-fiber cable, camera to the county trunk",
             Length=f"{f['length_ft']:.1f}", From=f"PB-{cid}", To=f["to"]))
    for k, (hx, hy) in enumerate(f["handholes"]):
        g = M.ground(hx, hy)
        el(f"HH-{k + 1}", "E-ITS-Fiber", [box((hx, hy, g - 3.0), (3.0, 2.0, 3.0))],
           asset(f"HH-{k + 1}", "Handhole", "Fiber handhole, 10.1 to 15 cu ft, 50 ft slack coil"))
    _, fal, fs, fo = N.FIBER_PB_EXIST
    ex = A[fal].xy(fs, fo)
    eg = M.ground(*ex)
    el("SPL", "E-ITS-Fiber", [box((ex[0], ex[1], eg - 2.25), (1.5, 0.5, 0.5))],
       asset("SPL", "Splice", "Fiber splice closure in the existing county pull box EX-FPB"))
    missing = set(led) - used
    assert not missing, f"ledger elements with no model element: {sorted(missing)}"
    # ---- existing features (no pay items)
    pipes, boxes = C.drainage()
    for bx in boxes:
        exist.append({"id": bx["id"], "level": "X-Drainage", "items": [], "props": asset(bx["id"], "Drainage structure", bx["type"]),
                      "prims": [box((bx["x"], bx["y"], bx["bot"]), (2 * bx["hl"], 2 * bx["hw"], bx["top"] - bx["bot"]))]})
    for pp in pipes:
        exist.append({"id": pp["id"], "level": "X-Drainage", "items": [], "props": asset(pp["id"], "Drainage pipe", pp["type"]),
                      "prims": [cyl(pp["a"], pp["b"], pp["r"])]})
    # overhead line along CR 45, underground in conduit where it passes under the SR 917 decks (clash.overhead_line)
    oh = C.overhead_line()
    for k, up in enumerate(oh["poles"]):
        x, y, g = up["x"], up["y"], up["ground"]
        exist.append({"id": up["id"], "level": "X-Power-OH", "items": [],
                      "props": asset(up["id"], "Utility pole", "Existing wood utility pole, 40 ft class 4"
                                     + (", riser to underground" if up["riser"] else ""), Station=station(up["sta"])),
                      "prims": [cone((x, y, g - C.UPOLE[1]), (x, y, g + C.UPOLE[2]), C.UPOLE[0], 0.3)]})
    for k, ug in enumerate(oh["underground"]):
        exist.append({"id": f"EX-UG-{k + 1}", "level": "X-Power-OH", "items": [],
                      "props": asset(f"EX-UG-{k + 1}", "Underground section",
                                     "Existing 120/240 V triplex in conduit under the SR 917 decks"),
                      "prims": [pipe(ug, 3.5 / 12)]})
    exist.append({"id": "EX-OH", "level": "X-Power-OH", "items": [],
                  "props": asset("EX-OH", "Overhead line", "Existing overhead 120/240 V triplex (assumed)"),
                  "prims": [{"t": "lstr", "p": [_pt(q) for q in sp]} for sp in oh["spans"]]})
    for k, ((poly, top, soffit), (dal, s0, s1)) in enumerate(zip(LT.decks(), LT.deck_info())):
        a = A[dal]
        lo, hi = a.sec["shoulders"][0] - LT.PARAPET, a.sec["shoulders"][1] + LT.PARAPET

        def prism(pl, z0, z1):
            return {"t": "prism", "poly": [_pt(c)[:2] for c in list(pl.exterior.coords)[:-1]],
                    "z0": round(z0, 3), "z1": round(z1, 3)}
        prims = [prism(a.strip(lo, hi, s0, s1), top - SLAB_T, top)]
        prims += [prism(a.strip(g - GIRDER_W / 2, g + GIRDER_W / 2, s0, s1), soffit, top - SLAB_T) for g in GIRDERS]
        exist.append({"id": f"EX-DECK-{k + 1}", "level": "X-Bridge", "items": [],
                      "props": asset(f"EX-DECK-{k + 1}", "Bridge deck", f"{LT.DECK_NAMES[k]}: {SLAB_T * 12:.0f} in. slab on "
                                     f"{len(GIRDERS)} girders, top {top:.2f}, bottom of girders {soffit:.2f} (flat at the "
                                     f"mid-span values the lighting calculation uses), assumed"),
                      "prims": prims})
    exist.append({"id": "EX-FPB", "level": "X-Fiber", "items": [],
                  "props": asset("EX-FPB", "Fiber pull box", "Existing county fiber pull box (assumed)"),
                  "prims": [box((ex[0], ex[1], eg - 3.0), (3.0, 2.0, 3.0))]})
    return {"levels": LEVELS, "files": {"lighting": prop, "existing": exist},
            "check": {"elements": len(prop), "items": Q.compute()}}


def main(parts):
    OUT.mkdir(parents=True, exist_ok=True)
    for p in parts:
        d = globals()[p]()
        (OUT / f"{p}.json").write_text(json.dumps(d, separators=(",", ":")))
        print(p, "->", OUT / f"{p}.json", round((OUT / f"{p}.json").stat().st_size / 1e6, 2), "MB")


if __name__ == "__main__":
    main(sys.argv[1:] or ["terrain", "geometry", "model"])
