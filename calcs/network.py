"""Electrical distribution: services, conduit network, circuits, voltage drop, conduit fill, ITS fiber route.

Services (assumed with the utility, HDM 12.6.1.2: outside the clear zone): two 120/240 V single-phase services
from the existing overhead line along CR 45, one each side of SR 917. Each has a meter, a service cabinet
with main breaker, a lighting contactor and photocell (670.40230008 / 670.60) on a concrete foundation
(670.40240008). Luminaires at 240 V, two wires + equipment ground.

Conduit network: a pull box beside every pole, at every service and at both ends of every road crossing.
Runs between pull boxes: 2 in. rigid plastic conduit (670.2602) in open-cut trench (206.03) at 30 in. cover;
road crossings by directional bore (683.94000304, 3 in. HDPE, room for future circuits). Pull boxes no more than
300 ft apart. Where the tree passes through a junction point without branching, the conduit only bends there:
the two runs are merged into one pull-box-to-pull-box run (or the bend gets a pull box if the merged run would
exceed 300 ft).
The network is a minimum spanning forest over the poles rooted at the two services, where an edge costs its
length plus 4x the length under pavement (bores) and may not cross an SR 917 barrel or a bridge.

Underdeck luminaires (HDM 12.7.2): on each SR 917 deck they are chained in 1 in. galvanized steel conduit on
the structure (670.2002) with a NEMA 4 junction box at each luminaire (670.41090611): along the girder bays and
across at diaphragm lines, to the nearer abutment, and down its face to a pull box at the toe of the abutment
slope (located from the LiDAR ground under the deck); that pull box joins the conduit network like a pole's.
No bridge plans: the route is schematic and the attachment is to be detailed against the bridge's plans.

Circuits: each service's tree is split into branch circuits of at most MAX_PER_CIRCUIT luminaires; 2-pole 20 A
breakers; conductor size is the smallest of #8 / #6 / #4 that keeps the branch voltage drop within 3% at the
farthest luminaire (NEC 210.19(A) Informational Note No. 4), with 1% allowed for the service conductors (5%
total).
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
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))
import elec as E  # noqa: E402
import lighting as L  # noqa: E402
import model as M  # noqa: E402

V = 240.0
PF = 0.95
MAX_PER_CIRCUIT = 10
PB_MAX = 300.0
PB_OFFSET = 3.0          # pull box this far from the pole, on the side away from the road
BORE_WEIGHT = 4.0
COVER_IN = 30

# Services: (id, alignment, station, offset) - assumed points of service, outside the clear zone of CR 45,
# behind the existing overhead line poles.
SERVICES = [("SVC-W", "CR45", 1300.0, 34.0), ("SVC-E", "CR45", 2560.0, 34.0)]
# ITS
CAMERA = ("CCTV-1", "RAMP_A", 330.0, 48.0)            # camera pole: right of Ramp A, outside both clear zones
FIBER_PB_EXIST = ("EX-FPB", "CR45", 3480.0, 30.0)      # existing fiber pull box (assumed), county fiber trunk
FIBER_OFF_CR = 28.0                                     # fiber conduit offset along CR 45 (right side)
LUM_W = {k: v[4] for k, v in L.LUM.items()}
UD_LEAD_FT = 3.0          # junction box to underdeck luminaire
UD_JB_SLACK = 2.0         # cable slack in each underdeck junction box
TOE_PB_OFF = 3.0          # toe pull box this far in front of the abutment slope toe
STRUCT_COND_UP = 0.5      # conduit on the structure this far above the bottom of the girders (in the bay), ft
CAMERA_VA = 480.0     # dome camera with heater/blower 120 VAC + field switch and media converter (assumed)
RISER_FT = 8.0            # pull box to pole base or cabinet: 3 ft run + 2.5 ft down and up
SLACK_FT = 5.0            # cable slack in each pull box (670 practice, 3 to 5 ft)
ARM_FT = 15.0             # davit arm wiring
EDGE_MAX = 420.0          # longest pull box to pull box link the network may use
BORE_PAD = 5.0            # bore extends this far past each paved edge
FIBER_PB_MAX = 600.0      # fiber handholes no more than this apart
STEINER_STEP = 100.0      # spacing of the optional junction points (Steiner candidates) along the roadsides
ALPHA = 0.3               # Prim-Dijkstra weight on the path back to the service (0 = shortest total conduit)
OUT = HERE / "out"


def _bridge_gaps():
    """SR 917 pavement a conduit may not cross in plan: everything except the bridge spans (under a bridge
    the conduit runs at grade under the deck)."""
    A = M.aligns()
    g = json.loads((ROOT / "data" / "geometry.json").read_text())["alignments"]
    parts = []
    for k in ("SR917_NB", "SR917_SB"):
        a = A[k]
        spans = sorted((min(s0, s1), max(s0, s1)) for s0, s1 in g[k]["bridge_stations"] if abs(s1 - s0) > 1)
        cuts, s = [], 0.0
        for s0, s1 in spans:
            cuts.append((s, s0)); s = s1
        cuts.append((s, a.length))
        for s0, s1 in cuts:
            if s1 - s0 > 1:
                parts.append(a.strip(a.sec["shoulders"][0] - 2, a.sec["shoulders"][1] + 2, s0, s1))
    from shapely.ops import unary_union
    return unary_union(parts)



def _drainage_keepout():
    """Plan keep-out around each existing drainage structure (data/drainage.json): a circle over the box (half the
    diagonal of its outside plan, which covers it at any rotation) widened by the 1 ft clearance criterion, the
    conduit radius and 0.25 ft for construction tolerance. Conduit routes stay out of it: structures are avoided,
    pipes are crossed (with the conduit lowered under them where the cover profile does not clear, clash.py)."""
    d = json.loads((ROOT / "data" / "drainage.json").read_text())
    from shapely.ops import unary_union
    circles = []
    for st in d["structures"]:
        w, ln = (3.0, 4.0) if st["type"].startswith("drop inlet") else (4.0, 5.0)
        circles.append(Point(*st["xy"]).buffer(math.hypot(w, ln) / 2 + 1.0 + 2.375 / 24 + 0.25, 32))
    return unary_union(circles)

class Node:
    def __init__(self, id, kind, x, y, align=None, sta=None, off=None, ref=None):
        self.id, self.kind, self.x, self.y = id, kind, float(x), float(y)
        self.align, self.sta, self.off, self.ref = align, sta, off, ref

    def dict(self):
        d = {"id": self.id, "kind": self.kind, "x": round(self.x, 2), "y": round(self.y, 2)}
        if self.align:
            d.update(align=self.align, sta=round(self.sta, 1), off=round(self.off, 1))
        if self.ref:
            d["serves"] = self.ref
        d["ground"] = round(float(M.ground(self.x, self.y)), 2)
        return d


def route(a: Node, b: Node):
    """Plan route of a conduit between two nodes: along the alignment (offset interpolated) when both sit on
    the same side of the same alignment, otherwise straight."""
    A = M.aligns()
    if a.align and a.align == b.align and a.off * b.off > 0:
        al = A[a.align]
        n = max(2, int(abs(b.sta - a.sta) / 10) + 1)
        ss = np.linspace(a.sta, b.sta, n)
        oo = np.linspace(a.off, b.off, n)
        pts = [al.xy(s, o) for s, o in zip(ss, oo)]
        pts[0], pts[-1] = (a.x, a.y), (b.x, b.y)
        return LineString(pts)
    return LineString([(a.x, a.y), (b.x, b.y)])


def paved_parts(line):
    """Bores: each stretch of the route under pavement, padded BORE_PAD each side, as (start, end) distances."""
    _, pav = M.pavement()
    inter = line.intersection(pav)
    geoms = [inter] if inter.geom_type == "LineString" else list(getattr(inter, "geoms", []))
    out = []
    for g in geoms:
        if g.is_empty or g.length < 0.5:
            continue
        d = sorted(line.project(Point(c)) for c in (g.coords[0], g.coords[-1]))
        out.append([max(0.0, d[0] - BORE_PAD), min(line.length, d[1] + BORE_PAD)])
    out.sort()
    merged = []
    for s0, s1 in out:
        if merged and s0 <= merged[-1][1] + 10:
            merged[-1][1] = max(merged[-1][1], s1)
        else:
            merged.append([s0, s1])
    return merged


def pb_xy(align, sta, off):
    """Pull box beside a pole: PB_OFFSET farther from the road than the pole."""
    o = off + math.copysign(PB_OFFSET, off)
    return M.aligns()[align].xy(sta, o), o


def abutment_toe(align, s_cross, s_end, soffit):
    """Walk the SR 917 centreline from the CR 45 crossing toward a bridge end over the LiDAR ground: the toe of
    the abutment slope is where the ground first rises 1 ft above the underpass floor, the seat where it comes
    within 1 ft of the soffit (the bottom of the girders)."""
    a = M.aligns()[align]
    step = 1.0 if s_end > s_cross else -1.0
    floor = M.ground(*a.xy(s_cross, 0.0))
    toe, s = None, s_cross
    while (s_end - s) * step > 0:
        z = M.ground(*a.xy(s, 0.0))
        if toe is None and z > floor + 1.0:
            toe = s
        if z >= soffit - 1.0:
            return toe, s
        s += step
    return toe, s_end


def structure_runs(uds, poles):
    """Conduit on the structure for each deck's underdeck luminaires (see the module notes): the chain runs from
    the luminaire farthest from the chosen abutment to the nearest, each step along the girder bay (SR 917
    direction) and across at a diaphragm, then along the bay to the abutment seat and down the slope to the toe
    pull box. The abutment used is the one that gives the shorter conduit (structure plus the straight line from
    the toe pull box to the nearest pole pull box)."""
    A = M.aligns()
    cr = A["CR45"]
    pole_pbs = [pb_xy(p["align"], p["sta"], p["off"])[0] for p in poles]
    out = []
    for d in sorted({u["deck_index"] for u in uds}):
        us = [u for u in uds if u["deck_index"] == d]
        poly, top, soffit = L.decks()[d]
        k, s0, s1 = L.deck_info()[d]
        a = A[k]
        p = LineString(cr.edge(0.0, step=2.0)).intersection(LineString(a.edge(0.0, step=2.0)))
        s_cross, _ = a.station_offset(p.x, p.y)
        uv = [(a.station_offset(u["x"], u["y"]), u) for u in us]
        best = None
        for s_end in (s0, s1):
            toe, seat = abutment_toe(k, s_cross, s_end, soffit)
            if toe is None:              # ground never rises before the seat: the conduit drops straight down
                toe = seat
            far = sorted(uv, key=lambda t: -abs(t[0][0] - s_end))
            chain = sum(abs(far[i + 1][0][0] - far[i][0][0]) + abs(far[i + 1][0][1] - far[i][0][1])
                        for i in range(len(far) - 1))
            (u_last, v_last), _ = far[-1]
            along = abs(seat - u_last)
            g_toe = M.ground(*a.xy(toe, v_last))
            drop = math.hypot(abs(seat - toe), soffit + STRUCT_COND_UP - g_toe)
            step = 1.0 if s_end > s_cross else -1.0
            pb_s = toe - step * TOE_PB_OFF
            x, y = a.xy(pb_s, v_last)
            link = min(math.hypot(x - px, y - py) for px, py in pole_pbs)
            total = chain + along + drop
            # 3D route for the model: conduit in the girder bay STRUCT_COND_UP above the bottom flange, along the
            # bay then across at the next luminaire's diaphragm line, to the seat, then down the slope to the toe
            zc = soffit + STRUCT_COND_UP
            uvz = []
            for i, ((u, v), _) in enumerate(far):
                if i:
                    uvz.append((u, far[i - 1][0][1], zc))
                uvz.append((u, v, zc))
            uvz += [(seat, v_last, zc), (toe, v_last, g_toe)]
            path = [[round(float(c), 2) for c in (*a.xy(u, v), z)] for u, v, z in uvz]
            jbs = [[round(float(c), 2) for c in (*a.xy(u + step, v), zc)] for (u, v), _ in far]
            if best is None or total + link < best[0]:
                best = (total + link, dict(deck=L.DECK_NAMES[d], deck_index=d, abutment_sta=round(seat, 1),
                                          toe_sta=round(toe, 1), luminaires=[t[1]["id"] for t in far],
                                          watts=round(sum(LUM_W[u["lum"]] for u in us), 1),
                                          underside_ft=round(chain + along, 1), drop_ft=round(drop, 1),
                                          structure_ft=round(total, 1), junction_boxes=len(us),
                                          pb=dict(x=round(x, 2), y=round(y, 2), align=k, sta=round(pb_s, 1),
                                                  off=round(v_last, 1)),
                                          tag="U" + ("NB" if k.endswith("NB") else "SB"), path=path,
                                          jb_xyz=jbs, align=k))
        out.append(best[1])
    return out


def build_nodes(poles, struct=()):
    A = M.aligns()
    nodes = []
    for sid, al, s, o in SERVICES:
        x, y = A[al].xy(s, o)
        nodes.append(Node(sid, "service", x, y, al, s, o))
    for p in poles:
        (x, y), o = pb_xy(p["align"], p["sta"], p["off"])
        nodes.append(Node(f"PB-{p['id']}", "pullbox", x, y, p["align"], p["sta"], o, ref=p["id"]))
    cr = A["CR45"]
    for st in struct:
        x, y = st["pb"]["x"], st["pb"]["y"]
        s, o = cr.station_offset(x, y)
        nodes.append(Node(f"PB-{st['tag']}", "pullbox", x, y, "CR45", s, o, ref=st["tag"]))
    cid, al, s, o = CAMERA
    (x, y), o2 = pb_xy(al, s, o)
    nodes.append(Node(f"PB-{cid}", "pullbox", x, y, al, s, o2, ref=cid))
    # optional junction points (Steiner candidates) along the roadsides; unused ones are pruned
    _, pav = M.pavement()
    k = 0
    for name, a in A.items():
        offs = [a.sec["shoulders"][1] + 8.0] + ([] if name.startswith("SR917") else [a.sec["shoulders"][0] - 8.0])
        for s in np.arange(20.0, a.length - 20.0, STEINER_STEP):
            for o in offs:
                x, y = a.xy(s, o)
                if pav.distance(Point(x, y)) < 6.0:
                    continue
                k += 1
                nodes.append(Node(f"J{k}", "junction", x, y, name, s, o))
    return nodes


def spanning_forest(nodes):
    """Prim's algorithm from a virtual root joined to both services at zero cost."""
    block = _bridge_gaps()
    keep = _drainage_keepout()
    n = len(nodes)
    cand = {}
    for i in range(n):
        for j in range(i + 1, n):
            a, b = nodes[i], nodes[j]
            if math.hypot(a.x - b.x, a.y - b.y) > EDGE_MAX or (a.kind == "service" and b.kind == "service"):
                continue
            ln = route(a, b)
            if ln.length > EDGE_MAX or ln.crosses(block) or ln.within(block) or ln.intersects(keep):
                continue
            bores = paved_parts(ln)
            bl = sum(s1 - s0 for s0, s1 in bores)
            cand[(i, j)] = (ln.length + BORE_WEIGHT * bl + (60.0 if bores else 0.0), ln, bores)
    # Steiner tree heuristic (Kou-Markowsky-Berman with a Prim-Dijkstra trade-off): shortest paths between the
    # required nodes (services, pole and camera pull boxes) over the full graph with junctions; a Prim-Dijkstra
    # tree on those distances (key = link + ALPHA x path back to the service, so long feeds are avoided without
    # paralleling conduits); the union of the chosen paths; then the shortest-path tree of that union.
    adj = {}
    for (a, b), (c, ln, bores) in cand.items():
        adj.setdefault(a, []).append((b, c)); adj.setdefault(b, []).append((a, c))
    import heapq

    def dijkstra(srcs, allowed=None):
        dist, par, h = {}, {}, []
        for i in srcs:
            dist[i] = 0.0; par[i] = None; heapq.heappush(h, (0.0, i))
        done = set()
        while h:
            d, i = heapq.heappop(h)
            if i in done:
                continue
            done.add(i)
            for j, c in adj.get(i, []):
                if allowed is not None and (min(i, j), max(i, j)) not in allowed:
                    continue
                if j not in dist or d + c < dist[j] - 1e-9:
                    dist[j] = d + c; par[j] = i; heapq.heappush(h, (d + c, j))
        return dist, par

    req = [i for i, nd in enumerate(nodes) if nd.kind != "junction"]
    svc = [i for i in req if nodes[i].kind == "service"]
    sp = {i: dijkstra([i]) for i in req}
    tree_d = {i: 0.0 for i in svc}
    h = [(sp[s0][0].get(j, math.inf), j, s0) for s0 in svc for j in req if j not in svc]
    heapq.heapify(h)
    links = []
    while h:
        k, j, i = heapq.heappop(h)
        if j in tree_d or k == math.inf:
            continue
        tree_d[j] = tree_d[i] + sp[i][0][j]
        links.append((i, j))
        for m in req:
            if m not in tree_d and m in sp[j][0]:
                heapq.heappush(h, (ALPHA * tree_d[j] + sp[j][0][m], m, j))
    allowed = set()
    for i, j in links:
        par = sp[i][1]
        q = j
        while par[q] is not None:
            allowed.add((min(q, par[q]), max(q, par[q]))); q = par[q]
    dist, parent = dijkstra(svc, allowed)
    inn = set(dist)
    missing = [nodes[i].id for i in range(n) if i not in inn and nodes[i].kind != "junction"]
    if missing:
        raise SystemExit(f"network: cannot reach {missing}")
    while True:                      # prune junctions that are leaves (or unreached)
        used = {i for i in parent.values() if i is not None and i >= 0}
        drop = [j for j, i in parent.items() if nodes[j].kind == "junction" and j not in used]
        if not drop:
            break
        for j in drop:
            del parent[j]
    edges = []
    for j, i in parent.items():
        if i is None:
            continue
        key = (min(i, j), max(i, j))
        c, ln, bores = cand[key]
        if key[0] != i:                      # orient from parent to child
            ln = LineString(list(ln.coords)[::-1])
            bores = [[ln.length - s1, ln.length - s0] for s0, s1 in bores][::-1]
        edges.append((i, j, ln, bores))
    return parent, edges


def split_runs(nodes, edges):
    """Turn each network link into conduit runs between pull boxes: add a pull box at each end of a bore
    (unless the link end is within 25 ft) and more pull boxes so no run exceeds PB_MAX."""
    runs = []
    k = 0
    for i, j, ln, bores in edges:
        stops = [0.0, ln.length]
        for s0, s1 in bores:
            for s in (s0, s1):
                if 25.0 < s < ln.length - 25.0:
                    stops.append(s)
        stops = sorted(set(round(s, 2) for s in stops))
        fine = [stops[0]]
        for s0, s1 in zip(stops[:-1], stops[1:]):
            m = math.ceil((s1 - s0) / PB_MAX)
            fine += [s0 + (s1 - s0) * q / m for q in range(1, m + 1)]
        ids = [nodes[i].id]
        for s in fine[1:-1]:
            k += 1
            p = ln.interpolate(s)
            nd = Node(f"PB-X{k}", "pullbox", p.x, p.y)
            nodes.append(nd); ids.append(nd.id)
        ids.append(nodes[j].id)
        for q, (s0, s1) in enumerate(zip(fine[:-1], fine[1:])):
            seg = _substring(ln, s0, s1)
            bl = sum(max(0.0, min(s1, b1) - max(s0, b0)) for b0, b1 in bores)
            runs.append({"from": ids[q], "to": ids[q + 1], "geom": seg, "length": seg.length, "bore": bl,
                         "trench": seg.length - bl, "link": (nodes[i].id, nodes[j].id)})
    return runs


def merge_bends(run_out, nodes, parent_ids):
    """Conduit runs meet at the Steiner junctions without a pull box when the junction only bends the route
    (two runs, same circuits): merge each such pair into one pull-box-to-pull-box run, so cable slack and the
    PB_MAX spacing count real pull boxes. A junction whose merged run would exceed PB_MAX, or where the runs
    differ, becomes a pull box (renamed PB-J..)."""
    by_id = {nd.id: nd for nd in nodes}
    rename = {}
    while True:
        deg = {}
        for r in run_out:
            for k in (r["from"], r["to"]):
                deg[k] = deg.get(k, 0) + 1
        cand = [k for k, d in deg.items() if by_id[k].kind == "junction"]
        if not cand:
            break
        j = cand[0]
        rin = [r for r in run_out if r["to"] == j]
        rout = [r for r in run_out if r["from"] == j]
        if (deg[j] == 2 and len(rin) == 1 and len(rout) == 1 and rin[0]["circuits"] == rout[0]["circuits"]
                and rin[0]["length_ft"] + rout[0]["length_ft"] <= PB_MAX):
            a, b = rin[0], rout[0]
            m = dict(a)
            m.update({"to": b["to"], "length_ft": round(a["length_ft"] + b["length_ft"], 1),
                      "trench_ft": round(a["trench_ft"] + b["trench_ft"], 1),
                      "bore_ft": round(a["bore_ft"] + b["bore_ft"], 1),
                      "conduit": max(a["conduit"], b["conduit"]), "fill_pct": max(a["fill_pct"], b["fill_pct"]),
                      "fill_limit_pct": min(a["fill_limit_pct"], b["fill_limit_pct"]),
                      "xy": a["xy"] + b["xy"][1:], "bends": a.get("bends", []) + [j] + b.get("bends", [])})
            run_out = [r for r in run_out if r is not a and r is not b] + [m]
            by_id[j].kind = "bend"
        else:
            nd = by_id[j]
            new = "PB-" + j
            nd.kind, nd.id = "pullbox", new
            by_id[new] = nd
            rename[j] = new
            for r in run_out:
                r["from"] = rename.get(r["from"], r["from"]); r["to"] = rename.get(r["to"], r["to"])
    parent_ids = {rename.get(k, k): rename.get(v, v) for k, v in parent_ids.items()}
    return run_out, parent_ids


def _substring(ln, s0, s1):
    from shapely.ops import substring
    return substring(ln, s0, s1)


def circuits(nodes, parent, poles, weight=None):
    """Group each service's luminaires into branch circuits of at most MAX_PER_CIRCUIT: subtrees of the feed
    tree are split until each fits, then neighbouring groups (in order around the service) are merged while
    they still fit, so a circuit is one contiguous part of the tree. `weight` gives the luminaires behind a
    pull box (1 for a pole; a deck's underdeck luminaires all sit behind its toe pull box)."""
    kids = {}
    for j, i in parent.items():
        if i is not None:
            kids.setdefault(i, []).append(j)
    weight = weight or {f"PB-{p['id']}": 1 for p in poles}
    lum = set(weight)
    size = lambda g: sum(weight[nodes[i].id] for i in g)

    def sub(i):
        out = [i] if nodes[i].id in lum else []
        for j in kids.get(i, []):
            out += sub(j)
        return out

    def split(i):
        allm = sub(i)
        if size(allm) <= MAX_PER_CIRCUIT:
            return [allm] if allm else []
        groups = []
        for j in kids.get(i, []):
            groups += split(j)
        if nodes[i].id in lum:
            w = weight[nodes[i].id]
            fit = [g for g in groups if size(g) + w <= MAX_PER_CIRCUIT]
            g = min(fit, key=size) if fit else None
            g.append(i) if g is not None else groups.append([i])
        return groups

    out = []
    for s, nd in enumerate(nodes):
        if nd.kind != "service":
            continue
        groups = []
        for c in kids.get(s, []):
            groups += split(c)
        cx = lambda g: math.atan2(np.mean([nodes[i].y for i in g]) - nd.y, np.mean([nodes[i].x for i in g]) - nd.x)
        groups.sort(key=cx)
        merged = []
        for g in groups:
            if merged and size(merged[-1]) + size(g) <= MAX_PER_CIRCUIT:
                merged[-1] += g
            else:
                merged.append(list(g))
        out += [{"service": nd.id, "members": g} for g in merged]
    for n, c in enumerate(out, 1):
        c["id"] = f"{c['service'][-1]}{n}"
    return out


def path_to_root(parent, i):
    p = []
    while parent[i] is not None:
        p.append((parent[i], i)); i = parent[i]
    return p[::-1]


def size_circuit(c, nodes, parent, link_len, link_pbs, loads, volts, poles_by_pb, sizes=("8", "6", "4"),
                 struct_by_pb=None):
    """Smallest conductor that keeps the drop to the farthest load within 3%. Current on each link is the sum of
    the circuit's loads beyond it; each load adds its own riser, pole and arm run on #10 (a deck's underdeck
    luminaires: the riser and the whole structure chain on #10, carrying the deck's full load, conservatively)."""
    struct_by_pb = struct_by_pb or {}
    links = {}
    for i in c["members"]:
        for e in path_to_root(parent, i):
            links.setdefault(e, 0.0)
            links[e] += loads[i]
    for awg in sizes:
        worst, at = 0.0, None
        for i in c["members"]:
            vd = 0.0
            for e in path_to_root(parent, i):
                L_ = link_len[e] + SLACK_FT * link_pbs[e]
                vd += E.vd_two_wire(links[e], L_, awg)
            p = poles_by_pb.get(nodes[i].id)
            st = struct_by_pb.get(nodes[i].id)
            if st:
                tail = RISER_FT + st["structure_ft"] + UD_LEAD_FT
            else:
                tail = RISER_FT + (p["pole_len"] + ARM_FT if p else 0.0)
            vd += E.vd_two_wire(loads[i], tail, "10")
            if vd > worst:
                worst, at = vd, nodes[i].id
        if worst / volts <= 0.03:
            break
    amps = sum(loads[i] for i in c["members"])
    far = max(sum(link_len[e] for e in path_to_root(parent, i)) for i in c["members"])
    return {"awg": awg, "vd_v": round(worst, 2), "vd_pct": round(100 * worst / volts, 2), "worst_at": at,
            "amps": round(amps, 2), "breaker": "2P 20 A" if volts == V else "1P 20 A",
            "breaker_ok": amps * 1.25 <= 20.0, "farthest_ft": round(far), "links": links}


def fiber_route():
    """CCTV fiber conduit: from the camera pull box along the right side of Ramp A to CR 45, then east along the
    right (south) side of CR 45 to the existing fiber pull box."""
    A = M.aligns()
    ra, cr = A["RAMP_A"], A["CR45"]
    cid, al, s, o = CAMERA
    (x0, y0), o0 = pb_xy(al, s, o)
    crl = LineString(cr.edge(0.0))
    pts = [(x0, y0)]
    for t in np.arange(s + 10, ra.length, 10):
        x, y = ra.xy(t, o0)
        if crl.distance(Point(x, y)) < FIBER_OFF_CR + 4:
            break
        pts.append((x, y))
    s_cr, _ = cr.station_offset(*pts[-1])
    s_end = FIBER_PB_EXIST[1] == "CR45" and FIBER_PB_EXIST[2]
    for t in np.arange(s_cr, s_end, 10):
        pts.append(tuple(cr.xy(t, FIBER_OFF_CR)))
    pts.append(tuple(cr.xy(s_end, FIBER_PB_EXIST[3])))
    ln = LineString(pts)
    m = math.ceil(ln.length / FIBER_PB_MAX)
    hh = [ln.interpolate(ln.length * q / m) for q in range(1, m)]
    return ln, hh, paved_parts(ln)


def main():
    lay = json.loads((OUT / "layout_final.json").read_text())
    poles = [p for p in lay["poles"] if p.get("kind", "pole") == "pole"]
    uds = [p for p in lay["poles"] if p.get("kind") == "underdeck"]
    struct = structure_runs(uds, poles)
    poles_by_pb = {f"PB-{p['id']}": p for p in poles}
    struct_by_pb = {f"PB-{st['tag']}": st for st in struct}
    weight = {f"PB-{p['id']}": 1 for p in poles} | {k: len(st["luminaires"]) for k, st in struct_by_pb.items()}
    watts = {f"PB-{p['id']}": LUM_W[p["lum"]] for p in poles} | {k: st["watts"] for k, st in struct_by_pb.items()}
    nodes = build_nodes(poles, struct)
    n0 = len(nodes)
    parent, edges = spanning_forest(nodes)
    runs = split_runs(nodes, edges)
    link_len, link_pbs = {}, {}
    idx = {nd.id: i for i, nd in enumerate(nodes[:n0])}
    for r in runs:
        e = (idx[r["link"][0]], idx[r["link"][1]])
        link_len[e] = link_len.get(e, 0.0) + r["length"]
        link_pbs[e] = link_pbs.get(e, 0) + 1
    loads = {}
    for i, nd in enumerate(nodes[:n0]):
        loads[i] = watts[nd.id] / (V * PF) if nd.id in watts else 0.0
    cams = [i for i, nd in enumerate(nodes[:n0]) if nd.ref == CAMERA[0]]
    lum_nodes = {i for i in loads if loads[i] > 0}
    # parent map restricted so the camera node is not a luminaire member
    circs = circuits(nodes[:n0], parent, poles, weight)
    for c in circs:
        c["members"] = [i for i in c["members"] if i in lum_nodes]
    for c in circs:
        c.update(size_circuit(c, nodes, parent, link_len, link_pbs, loads, V, poles_by_pb, struct_by_pb=struct_by_pb))
    # camera: 120 V, its own circuit from the service its tree leads to
    cam = cams[0]
    root = path_to_root(parent, cam)[0][0]
    loads_cam = dict(loads); loads_cam[cam] = CAMERA_VA / 120.0
    cc = {"service": nodes[root].id, "members": [cam], "id": f"{nodes[root].id[-1]}-CAM"}
    cc.update(size_circuit(cc, nodes, parent, link_len, link_pbs, loads_cam, 120.0, {}, sizes=("10", "8", "6", "4")))
    # conductors in every run
    per_link = {}
    for c in circs + [cc]:
        for e in c["links"]:
            per_link.setdefault(e, []).append(c)
    run_out = []
    for r in runs:
        e = (idx[r["link"][0]], idx[r["link"][1]])
        cs = per_link.get(e, [])
        cond = [(c["awg"], 2) for c in cs]
        ncond = sum(n for _, n in cond) + 1
        size = "2"
        f = E.fill(cond, size, bare=[("6", 1)])
        if f > E.fill_limit(ncond):
            size = "3"; f = E.fill(cond, size, bare=[("6", 1)])
        run_out.append({"from": r["from"], "to": r["to"], "length_ft": round(r["length"], 1),
                        "trench_ft": round(r["trench"], 1), "bore_ft": round(r["bore"], 1), "conduit": size,
                        "circuits": [c["id"] for c in cs], "conductors": [f"2#{c['awg']}" for c in cs] + ["1#6 bare"],
                        "fill_pct": round(100 * f, 1), "fill_limit_pct": round(100 * E.fill_limit(ncond)),
                        "xy": [[round(x, 2), round(y, 2)] for x, y in r["geom"].coords]})
    parent_ids = {nodes[j].id: nodes[i].id for j, i in parent.items() if i is not None}
    run_out, parent_ids = merge_bends(run_out, nodes, parent_ids)
    # services
    svcs = []
    for sid, al, s, o in SERVICES:
        cs = [c for c in circs if c["service"] == sid]
        w = sum(watts[nodes[i].id] for c in cs for i in c["members"])
        va = w / PF + (CAMERA_VA if cc["service"] == sid else 0.0)
        amps = va / V
        main_bkr = next(b for b in (30, 40, 60, 100) if b >= 1.25 * amps)
        svcs.append({"id": sid, "align": al, "sta": s, "off": o,
                     "luminaires": sum(weight[nodes[i].id] for c in cs for i in c["members"]),
                     "lighting_w": round(w, 1), "total_va": round(va), "amps_240": round(amps, 2),
                     "main_breaker": f"2P {max(main_bkr, 60)} A",
                     "branch_circuits": [c["id"] for c in cs] + ([cc["id"]] if cc["service"] == sid else [])})
    fl, hh, fb = fiber_route()
    def ser(c):
        mem = []
        for i in c["members"]:
            nid = nodes[i].id
            mem += ([poles_by_pb[nid]["id"]] if nid in poles_by_pb else
                    struct_by_pb[nid]["luminaires"] if nid in struct_by_pb else [nodes[i].ref])
        return {k: v for k, v in c.items() if k != "links"} | {"members": mem,
                                                                "load_pullboxes": [nodes[i].id for i in c["members"]]}
    out = {"nodes": [nd.dict() for nd in nodes if nd.kind in ("service", "pullbox", "bend")],
           "parent": parent_ids,
           "runs": run_out, "circuits": [ser(c) for c in circs], "camera_circuit": ser(cc), "services": svcs,
           "structure": struct,
           "fiber": {"length_ft": round(fl.length, 1), "xy": [[round(x, 2), round(y, 2)] for x, y in fl.coords],
                     "handholes": [[round(p.x, 2), round(p.y, 2)] for p in hh], "bores": fb,
                     "to": FIBER_PB_EXIST[0]},
           "totals": {"trench_ft": round(sum(r["trench_ft"] for r in run_out)),
                      "bore_ft": round(sum(r["bore_ft"] for r in run_out)),
                      "pullboxes": sum(1 for nd in nodes if nd.kind == "pullbox"),
                      "conduit_2in_rpc_trench_ft": round(sum(r["trench_ft"] for r in run_out)),
                      "conduit_3in_hdpe_bore_ft": round(sum(r["bore_ft"] for r in run_out))}}
    (OUT / "network.json").write_text(json.dumps(out, indent=1))
    print("runs", len(run_out), "totals", out["totals"])
    for c in out["circuits"] + [out["camera_circuit"]]:
        print(c["id"], c["service"], len(c["members"]), f"#{c['awg']}", f"{c['vd_pct']}%", c["amps"], "A",
              c["farthest_ft"], "ft", "ok" if c["breaker_ok"] else "BREAKER")
    for s in svcs:
        print(s)
    for st in struct:
        print(st["deck"], st["luminaires"], f"{st['structure_ft']} ft on the structure "
              f"({st['underside_ft']} under the deck + {st['drop_ft']} down the abutment), toe PB at {st['pb']}")
    print("fiber", out["fiber"]["length_ft"], "ft, handholes", len(hh), "bores", fb)
    print("max fill", max(r["fill_pct"] for r in run_out), "| longest pull box to pull box run",
          max(r["length_ft"] for r in run_out), "ft | bends without a pull box",
          sum(len(r.get("bends", [])) for r in run_out))


if __name__ == "__main__":
    main()
