"""Pole layout search and the 3D placement checks.

Placement rules checked at every pole (the 3D check, from the LiDAR ground and the finished-grade model):
  R1 gore: no pole in the gore area of an exit ramp (between the main road and the ramp, or straight ahead of the
     nose) within 50 m (164 ft) of the physical gore (HDM 12.5.1.2 item 1). Poles on the outer side of the ramp are
     not rejected; the design report lists those inside the 164 ft circle.
  R2 slope: the side slope prior to the breakaway base is 1:6 or flatter (HDM 12.4.2.1 B); measured as the
     steepest 3 ft window of LiDAR ground from the shoulder edge to 1.5 ft past the base.
  R3 reveal: anchor bolts / foundation no more than 4 in. (100 mm) above ground (HDM 12.4.2.1 B). The
     top of the foundation is set at the ground + 4 in. at its center (lighting.py). What is checked is the ground
     fall across the 2 ft foundation, <= 4 in. in the four compass directions, not the height of the downhill edge
     (design report, sections 3 and 10).
  R4 median: no poles in the freeway median (HDM 12.5.1).
  R5 clearance: pole and foundation clear of all pavement (2 ft min. behind the shoulder edge).
  R6 overhead line: pole at least 10 ft horizontally from the existing overhead 120/240 V line.
  R8 bridge: pole at least 10 ft (plan) from the SR 917 bridge decks, and a pole below a deck has its
     luminaire clear of the deck footprint (a bucket truck on CR 45 must reach it; no poles on the structure).
Underdeck luminaires (HDM 12.7.2) are checked for:
  U1 under the deck: at least 3 ft inside the deck edges (in a girder bay, not on the fascia).
  U2 vertical clearance: bottom of the luminaire at least 14 ft 6 in. above CR 45 (HDM Chapter 2 minimum
     for a non-freeway road), so the light does not cost the underpass any clearance.
  Clear zone (HDM Exhibit 10-1, 55 mph, over 6,000 AADT, 1:6 or flatter: 23 ft; 40 mph ramps,
     1,500-6,000 AADT: 13 ft; 45 mph CR 45 over 6,000: 21 ft): reported for each pole. Breakaway aluminum
     poles are allowed inside it (HDM 12.4.2.1 B), so a pole inside the clear zone passes only if R2 and R3 pass.

Layout: a mixed-integer program per group of zones (gores, terminals, then CR 45 with both underpasses),
each holding the light of the groups before it fixed, solved on a 5 ft grid (3 ft in the underpasses); every
solution is then checked on the 5 ft and 1 ft grids, and any grid point that breaks the uniformity ratio is
added to the program as a constraint until the zone passes on both. A last pass re-solves any group whose
zones were spoiled by light from later groups.

Usage: python calcs/layout.py             (writes calcs/out/layout_first.json, layout_final.json, placement checks)
       python calcs/layout.py --recheck   (tests the saved layouts again without solving; run by rebuild.sh)
"""
from __future__ import annotations

import json
import math
import pathlib
import sys

import numpy as np
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))
import lighting as L  # noqa: E402
import model as M  # noqa: E402
import dem  # noqa: E402

OUT = HERE / "out"
STEP = 20.0
BEHIND = (3.0, 5.0, 8.0, 12.0)   # candidate pole offsets behind the shoulder edge, ft
MIN_SPACING = 80.0
GORE_KEEP = 164.0
OH_LINE_OFF = 40.0      # existing overhead line: 40 ft right of the CR 45 trace (south/east side), assumed
CLEAR_ZONE = {"SR917": 23.0, "RAMP": 13.0, "CR45": 21.0}
DECK_CLEAR = 10.0       # R8: pole to bridge deck footprint, ft
UD_INSET = 3.0          # U1: underdeck luminaire inside the deck edges, ft
UD_STEP = 4.0           # underdeck candidate spacing along CR 45, ft
UD_OFFS = (-14.0, -11.0, -5.5, 5.5, 11.0, 14.0)   # over the shoulders, the edge lines and the lane centres
UD_SPACING = 8.0        # underdeck luminaires at least one girder bay apart, ft
COST_POLE = 1.0         # relative cost: pole, foundation, arm and luminaire
COST_UD = 0.4           # underdeck luminaire, bracket and its share of conduit on the structure


def oh_line():
    cr = M.aligns()["CR45"]
    return LineString(cr.edge(OH_LINE_OFF))


def median():
    A = M.aligns()
    nb, sb = A["SR917_NB"], A["SR917_SB"]
    # polygon between the two barrels' left (median) shoulder edges
    a = nb.edge(nb.sec["shoulders"][0])
    b = sb.edge(sb.sec["shoulders"][0])
    from shapely.geometry import Polygon
    return Polygon(np.vstack([a, b])).buffer(0)


def steepest(x, y, r=5.0):
    pts = [(x + r * math.cos(t), y + r * math.sin(t)) for t in np.radians(np.arange(0, 360, 30))]
    z0 = M.ground(x, y)
    return max(abs(M.ground(px, py) - z0) / r for px, py in pts)


def approach_slope(p):
    """Steepest 3 ft window of existing ground on the line a vehicle would cross from the outside edge of the
    shoulder to the pole base (HDM 12.4.2.1 B: the side slope prior to the breakaway base)."""
    a = M.aligns()[p.align]
    edge = a.sec["shoulders"][1] if p.off > 0 else a.sec["shoulders"][0]
    n = int(abs(p.off - edge)) + 1
    offs = np.linspace(edge, p.off + (1.5 if p.off > 0 else -1.5), max(n + 2, 4))
    pts = [a.xy(p.sta, o) for o in offs]
    z = np.array([M.ground(x, y) for x, y in pts])
    d = np.abs(offs - offs[0])
    worst = 0.0
    for i in range(len(d)):
        for j in range(i + 1, len(d)):
            if d[j] - d[i] >= 3.0:
                worst = max(worst, abs(z[j] - z[i]) / (d[j] - d[i]))
                break
    return worst


def checks_underdeck(p):
    poly = L.decks()[p.deck][0]
    inset = poly.exterior.distance(Point(p.x, p.y)) if poly.contains(Point(p.x, p.y)) else 0.0
    return {"U1 under the deck, 3 ft inside its edges": (inset >= UD_INSET - 1e-6, round(inset, 1)),
            "U2 vertical clearance >= 14 ft 6 in.": (p.clearance >= L.MIN_VERT_CLEAR, round(p.clearance, 2))}


def checks(p, first=False):
    """Placement rule results for a pole (dict of rule -> (ok, value))."""
    if p.kind == "underdeck":
        return checks_underdeck(p)
    A = M.aligns()
    G = M.gores()
    _, pav = M.pavement()
    pt = Point(p.x, p.y)
    res = {}
    # R1: inside the gore area of an exit ramp (between the barrel's right shoulder edge and the ramp's left
    # shoulder edge, or straight ahead of the nose) and within 164 ft of the physical gore.
    dg = None
    for g in G.values():
        if g["kind"] != "exit":
            continue
        d = math.hypot(p.x - g["xy"][0], p.y - g["xy"][1])
        if d >= GORE_KEEP:
            continue
        m, r = A[g["barrel"]], A[g["ramp"]]
        sm, om = m.station_offset(p.x, p.y)
        sr, orr = r.station_offset(p.x, p.y)
        if om > m.sec["shoulders"][1] - 0.01 and orr < r.sec["shoulders"][0] + 0.01:
            dg = d if dg is None else min(dg, d)
    res["R1 not in exit gore area within 164 ft"] = (dg is None, "" if dg is None else round(dg, 1))
    s = approach_slope(p)
    res["R2 approach slope 1:6 or flatter"] = (s <= 1 / 6 + 1e-9, f"1:{1 / s:.1f}" if s > 1e-3 else "flat")
    fall = max(abs(M.ground(p.x + dx, p.y + dy) - M.ground(p.x, p.y)) for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]) * 2
    res["R3 reveal <= 4 in."] = (fall * 12 <= 4.0, round(fall * 12, 1))
    res["R4 not in median"] = (not median().contains(pt), "")
    dpav = pav.distance(pt) if not pav.contains(pt) else 0.0
    res["R5 clear of pavement"] = (dpav >= 2.0, round(dpav, 1))
    doh = oh_line().distance(pt)
    res["R6 overhead line >= 10 ft"] = (doh >= 10.0, round(doh, 1))
    dd, over = None, False
    for poly, top, soffit in L.decks():
        d = poly.distance(pt)
        dd = d if dd is None else min(dd, d)
        if p.base < soffit and poly.contains(Point(p.lx, p.ly)):
            over = True
    res["R8 bridge: >= 10 ft from deck, luminaire reachable"] = (dd >= DECK_CLEAR and not over,
                                                                 f"{dd:.1f}" + (", luminaire over deck" if over else ""))
    # clear zone: distance from the nearest through traveled-way edge
    best = None
    for k, a in A.items():
        s_, o = a.station_offset(p.x, p.y)
        if s_ <= 0.5 or s_ >= a.length - 0.5:
            continue
        lane = a.sec["lanes"][1] if o > 0 else a.sec["lanes"][0]
        d = abs(o) - abs(lane)
        if best is None or d < best[0]:
            best = (d, k)
    cz = CLEAR_ZONE[M.kind(best[1])]
    res["clear zone"] = (True, f"{best[0]:.1f} ft from {M.NAMES[best[1]]} lane edge; CZ {cz:.0f} ft; "
                               + ("inside (breakaway)" if best[0] < cz else "outside"))
    return res


def passes(p):
    return all(ok for ok, _ in checks(p).values())


def candidates(Zs, rules=True):
    A = M.aligns()
    zall = unary_union([poly for _, poly in Zs.values()])
    near = zall.buffer(120)
    out = []
    for k, a in A.items():
        offs = [a.sec["shoulders"][1] + e for e in BEHIND]
        if not k.startswith("SR917"):
            offs += [a.sec["shoulders"][0] - e for e in BEHIND]
        for s in np.arange(10, a.length - 10, STEP):
            for off in offs:
                x, y = a.xy(s, off)
                if not near.contains(Point(x, y)):
                    continue
                for lum in ("L172", "L100"):
                    p = L.Pole("c", k, s, off, lum)
                    if rules and not passes(p):
                        continue
                    if not rules:
                        # even the first layout keeps poles off pavement and out of the median
                        c = checks(p)
                        if not (c["R4 not in median"][0] and c["R5 clear of pavement"][0]):
                            continue
                    out.append(p)
    return out


def underdeck_candidates():
    """Underdeck luminaire sites: every UD_STEP ft along CR 45 at the UD_OFFS offsets, under each deck at least
    UD_INSET ft inside its edges, in each lumen package."""
    cr = M.aligns()["CR45"]
    types = [k for k in L.LUM if k.startswith("U")]
    out = []
    for d, (poly, top, soffit) in enumerate(L.decks()):
        inner = poly.buffer(-UD_INSET)
        ss = [s for s in np.arange(0.0, cr.length, 1.0) if any(inner.contains(Point(*cr.xy(s, o))) for o in UD_OFFS)]
        for s in np.arange(math.floor(min(ss)), max(ss) + 0.1, UD_STEP):
            for off in UD_OFFS:
                if not inner.contains(Point(*cr.xy(s, off))):
                    continue
                for lum in types:
                    p = L.Underdeck("c", s, off, lum, d)
                    if all(ok for ok, _ in checks_underdeck(p).values()):
                        out.append(p)
    return out


ZONE_GRID = {"underpass": 3.0}      # design grid of the program, ft (5 ft elsewhere: a subset of the 1 ft grid)


def groups(Zs):
    """Zones solved together, in order: each gore, each terminal, then CR 45 with both underpasses (the
    underdeck luminaires and the county road poles light both, so they are chosen in one program)."""
    return ([[k] for k in Zs if Zs[k][0] == "gore"] + [[k] for k in Zs if Zs[k][0] == "terminal"]
            + [[k for k in Zs if Zs[k][0] in ("underpass", "cr")]])


def cost(c):
    if c.kind == "underdeck":
        return COST_UD + 0.002 * L.LUM[c.lum][4]
    return COST_POLE + (0.08 if c.lum == "L172" else 0.0)


class Grids:
    """Grid points (x, y, finished grade) of each zone at each spacing, computed once."""

    def __init__(self, Zs):
        self.Zs, self.cache = Zs, {}

    def __call__(self, k, step):
        if (k, step) not in self.cache:
            X, Y = L.grid_points(self.Zs[k][1], step)
            self.cache[(k, step)] = (X, Y, L.zone_z(k, X, Y))
        return self.cache[(k, step)]


def light(lums, X, Y, Z):
    E = np.zeros(len(X))
    for q in lums:
        E += L.illum(q, X, Y, Z)
    return E


def zone_result(k, Zs, G, lums, step):
    tgt, ratio = L.CRIT[Zs[k][0]]
    E = light(lums, *G(k, step))
    avg, mn = float(E.mean()), float(E.min())
    return E, avg, mn, bool(avg >= tgt and mn > 0 and avg / mn <= ratio)


CHECK_STEPS = (5.0, 1.0)


def solve_group(keys, Zs, G, cands, fixed, label, margin=(1.01, 0.98), time_limit=150, reach=170.0, max_iter=15):
    """Fewest poles (underdeck luminaires count COST_UD of a pole; then least wattage) that make every zone in
    `keys` pass, with the light of `fixed` luminaires held. Mixed-integer program (HiGHS via scipy):
      x_i in {0,1} for each candidate within `reach` of the zones, mu_k = minimum illuminance in zone k,
      sum_i x_i E_i(p) + E_fixed(p) >= mu_k                  for the constraint points p of zone k
      sum_i x_i avg_ik(s) + avg_fixed_k(s) >= margin_avg * target_k                 (s = 5 ft and 1 ft grids)
      sum_i x_i avg_ik(s) + avg_fixed_k(s) <= margin_ratio * ratio_k * mu_k
      x_i + x_j <= 1 for poles closer than MIN_SPACING (underdeck luminaires: UD_SPACING)
    The averages are exact (taken over the full 5 ft and 1 ft grids for every candidate). The constraint points
    start as the design grid; after each solve the 5 ft and 1 ft grids are checked and the points that break
    the ratio are added, until both pass."""
    from scipy.optimize import milp, LinearConstraint, Bounds
    from scipy.sparse import coo_matrix, csr_matrix, vstack
    near = unary_union([Zs[k][1] for k in keys]).buffer(reach)
    fp = [q for q in fixed if q.kind == "pole"]
    fu = [q for q in fixed if q.kind == "underdeck"]
    cs = [c for c in cands if near.contains(Point(c.x, c.y)) and
          all(math.hypot(c.x - q.x, c.y - q.y) >= (MIN_SPACING if c.kind == "pole" else UD_SPACING)
              for q in (fp if c.kind == "pole" else fu))]
    n, K = len(cs), len(keys)
    pts, avg_rows, mavg = {}, {}, {}
    for k in keys:
        X, Y, Z = G(k, ZONE_GRID.get(Zs[k][0], 5.0))
        pts[k] = [np.array([L.illum(c, X, Y, Z) for c in cs]).T, light(fixed, X, Y, Z)]
        avg_rows[k] = []
        for step in CHECK_STEPS:
            X, Y, Z = G(k, step)
            avg_rows[k].append((np.array([L.illum(c, X, Y, Z).mean() for c in cs]), light(fixed, X, Y, Z).mean()))
        mavg[k] = margin[0]
    pr, pc = [], []
    for i in range(n):
        for j in range(i + 1, n):
            if cs[i].kind == cs[j].kind and math.hypot(cs[i].x - cs[j].x, cs[i].y - cs[j].y) < \
                    (MIN_SPACING if cs[i].kind == "pole" else UD_SPACING):
                r = len(pr) // 2
                pr += [r, r]; pc += [i, j]
    npairs = len(pr) // 2
    P = coo_matrix((np.ones(len(pr)), (pr, pc)), shape=(npairs, n + K)).tocsr()
    # cliques: each candidate with every candidate of its kind within half the spacing of it (all mutually too
    # close, so at most one of them); far tighter than the pairs alone for the relaxation
    xy = np.array([[c.x, c.y] for c in cs])
    cr_, cc_, seen = [], [], set()
    for i in range(n):
        half = (MIN_SPACING if cs[i].kind == "pole" else UD_SPACING) / 2
        J = tuple(int(j) for j in np.where(np.hypot(*(xy - xy[i]).T) < half)[0] if cs[j].kind == cs[i].kind)
        if len(J) > 2 and J not in seen:
            seen.add(J)
            cr_ += [len(seen) - 1] * len(J); cc_ += list(J)
    Q = coo_matrix((np.ones(len(cr_)), (cr_, cc_)), shape=(len(seen), n + K)).tocsr()
    P = vstack([P, Q]).tocsr()
    npairs = P.shape[0]
    costv = np.r_[[cost(c) for c in cs], np.zeros(K)]
    for it in range(1, max_iter + 1):
        blocks, lo, hi = [], [], []
        for kk, k in enumerate(keys):
            tgt, ratio = L.CRIT[Zs[k][0]]
            C, b = pts[k]
            A = np.zeros((C.shape[0], n + K)); A[:, :n] = C; A[:, n + kk] = -1.0
            blocks.append(csr_matrix(A)); lo.append(-b); hi.append(np.full(len(b), np.inf))
            for av, b0 in avg_rows[k]:
                r1 = np.zeros((1, n + K)); r1[0, :n] = av
                r2 = r1.copy(); r2[0, n + kk] = -margin[1] * ratio
                blocks += [csr_matrix(r1), csr_matrix(r2)]
                lo += [[mavg[k] * tgt - b0], [-np.inf]]; hi += [[np.inf], [-b0]]
        blocks.append(P); lo.append(np.full(npairs, -np.inf)); hi.append(np.ones(npairs))
        res = milp(costv, constraints=LinearConstraint(vstack(blocks).tocsr(), np.concatenate(lo), np.concatenate(hi)),
                   integrality=np.r_[np.ones(n), np.zeros(K)],
                   bounds=Bounds(np.zeros(n + K), np.r_[np.ones(n), np.full(K, np.inf)]),
                   options={"time_limit": time_limit, "disp": False, "mip_rel_gap": 0.01})
        if res.x is None:
            raise SystemExit(f"{label}: no feasible layout from {n} candidates ({res.message})")
        new = [cs[i] for i in range(n) if res.x[i] > 0.5]
        added, notes = 0, []
        for k in keys:
            tgt, ratio = L.CRIT[Zs[k][0]]
            for step in CHECK_STEPS:
                E, avg, mn, ok = zone_result(k, Zs, G, fixed + new, step)
                if ok:
                    continue
                notes.append(f"{k} @{step:g} ft avg {avg:.2f} min {mn:.2f}")
                if avg < tgt:
                    mavg[k] *= max(1.01, 1.005 * tgt / avg)
                if mn <= 0 or avg / mn > ratio:
                    X, Y, Z = G(k, step)
                    v = np.where(E * ratio < avg * 1.02)[0] if mn > 0 else np.where(E <= 0)[0]
                    v = v[np.argsort(E[v])]
                    pick = np.r_[v[:150], v[150::10]][:400]
                    Cn = np.array([L.illum(c, X[pick], Y[pick], Z[pick]) for c in cs]).T
                    pts[k] = [np.vstack([pts[k][0], Cn]), np.r_[pts[k][1], light(fixed, X[pick], Y[pick], Z[pick])]]
                    added += len(pick)
        kinds = f"{sum(c.kind == 'pole' for c in new)} poles + {sum(c.kind == 'underdeck' for c in new)} underdeck"
        print(f"{label}: round {it}: {kinds} from {n} candidates ({res.message.split('.')[0]})"
              + (f"; fails {'; '.join(notes)}; +{added} points" if notes else "; passes 5 ft and 1 ft"), flush=True)
        if not notes:
            return new
    raise SystemExit(f"{label}: still failing after {max_iter} rounds")


def search_groups(Zs, cands, label, rounds=3, **kw):
    """Solve the groups in order, then re-solve any group whose zones fail once every group's light is in
    (light from later groups can raise a zone's average more than its minimum)."""
    G = Grids(Zs)
    gs = groups(Zs)
    chosen = {}
    for gi, keys in enumerate(gs):
        fixed = [q for v in chosen.values() for q in v]
        chosen[gi] = solve_group(keys, Zs, G, cands, fixed, f"{label}: {' + '.join(keys)}", **kw)
    for rnd in range(1, rounds + 1):
        allp = [q for v in chosen.values() for q in v]
        bad = [gi for gi, keys in enumerate(gs)
               if not all(zone_result(k, Zs, G, allp, step)[3] for k in keys for step in CHECK_STEPS)]
        if not bad:
            break
        for gi in bad:
            fixed = [q for gj, v in chosen.items() if gj != gi for q in v]
            chosen[gi] = solve_group(gs[gi], Zs, G, cands, fixed, f"{label} repair {rnd}: {' + '.join(gs[gi])}", **kw)
    else:
        allp = [q for v in chosen.values() for q in v]
        if not all(zone_result(k, Zs, G, allp, step)[3] for k in Zs for step in CHECK_STEPS):
            raise SystemExit(f"{label}: zones still failing after {rounds} repair rounds")
    return [q for v in chosen.values() for q in v]


def name_poles(poles):
    """Number poles L1, L2, ... in order along the alignments: SR 917 NB, ramps A and B, SR 917 SB, ramps C and
    D, CR 45; then the underdeck luminaires U1, U2, ... along CR 45."""
    order = ["SR917_NB", "RAMP_A", "RAMP_B", "SR917_SB", "RAMP_C", "RAMP_D", "CR45"]
    pl = sorted((p for p in poles if p.kind == "pole"), key=lambda p: (order.index(p.align), p.sta))
    ud = sorted((p for p in poles if p.kind == "underdeck"), key=lambda p: (p.sta, p.off))
    for i, p in enumerate(pl, 1):
        p.id = f"L{i}"
    for i, p in enumerate(ud, 1):
        p.id = f"U{i}"
    return pl + ud


def main():
    OUT.mkdir(exist_ok=True)
    Zs = L.zones()
    ud = underdeck_candidates()
    first = name_poles(search_groups(Zs, candidates(Zs, rules=False) + ud, "first layout (no placement rules)"))
    final = name_poles(search_groups(Zs, candidates(Zs, rules=True) + ud, "final layout (placement rules applied)"))
    for tag, poles in (("first", first), ("final", final)):
        res = L.evaluate(poles, Zs)
        res1 = L.evaluate(poles, Zs, step=1.0)
        chk = {p.id: {k: [bool(v[0]), v[1]] for k, v in checks(p).items()} for p in poles}
        (OUT / f"layout_{tag}.json").write_text(json.dumps({"poles": [p.dict() for p in poles], "zones": res,
                                                            "zones_1ft": res1, "checks": chk}, indent=1))
        bad = [pid for pid, c in chk.items() if not all(v[0] for v in c.values())]
        print(tag, "zones:", {k: (v["avg_lux"], v["avg_min"], v["pass"]) for k, v in res.items()})
        print(tag, "zones 1 ft:", {k: (v["avg_lux"], v["avg_min"], v["pass"]) for k, v in res1.items()})
        print(tag, "poles failing a rule:", bad)


def recheck():
    """Re-evaluate the saved layouts with the current pole and luminaire model (after a change to the pole
    heights, such as adding the transformer base) without re-solving: rebuild every luminaire from its
    alignment, station, offset and luminaire type, recompute the zones at 5 ft and 1 ft and the placement
    checks, and rewrite the JSON. Stops with the failing zones if any; the fix is then a re-solve (main)."""
    Zs = L.zones()
    failing = []
    for tag in ("first", "final"):
        d = json.loads((OUT / f"layout_{tag}.json").read_text())
        poles = [L.from_dict(q) for q in d["poles"]]
        res = L.evaluate(poles, Zs)
        res1 = L.evaluate(poles, Zs, step=1.0)
        chk = {q.id: {k: [bool(v[0]), v[1]] for k, v in checks(q).items()} for q in poles}
        old = {q["id"]: q for q in d["poles"]}
        moved = [(q.id, round(old[q.id]["lum_z"], 2), round(q.lz, 2), old[q.id]["pole_len"], q.pole_len)
                 for q in poles if q.kind == "pole" and abs(old[q.id]["lum_z"] - q.lz) > 0.3]
        (OUT / f"layout_{tag}.json").write_text(json.dumps({"poles": [q.dict() for q in poles], "zones": res,
                                                            "zones_1ft": res1, "checks": chk}, indent=1))
        bad = [pid for pid, c in chk.items() if not all(v[0] for v in c.values())]
        print(tag, "zones:", {k: (v["avg_lux"], v["avg_min"], v["pass"]) for k, v in res.items()})
        print(tag, "zones 1 ft:", {k: (v["avg_lux"], v["avg_min"], v["pass"]) for k, v in res1.items()})
        print(tag, "poles failing a rule:", bad)
        print(tag, "luminaires more than 0.3 ft higher or lower than before (id, old z, new z, old pole, new pole):",
              moved)
        failing += [(tag, k, step) for step, r in ((5, res), (1, res1)) for k, v in r.items() if not v["pass"]]
        if tag == "final":           # the first layout breaks the placement rules on purpose (see main)
            failing += [(tag, pid, "rule") for pid in bad]
    if failing:
        raise SystemExit(f"recheck: failing {failing}")
    print("recheck: every zone passes at 5 ft and 1 ft; no pole breaks a placement rule")


if __name__ == "__main__":
    recheck() if "--recheck" in sys.argv else main()
