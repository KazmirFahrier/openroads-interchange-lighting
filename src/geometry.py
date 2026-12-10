"""Design alignments traced from the site's road centerlines, with stationing and vertical profiles.

Horizontal: each centerline (OpenStreetMap ways chained end to end, see osm_roads.py) is simplified to a
set of PIs (Douglas-Peucker, TOL_H ft), and each interior PI gets the circular curve radius that best fits
the traced points (grid search, tangent lengths limited so curves do not overlap). The result is a
tangent-curve-tangent chain, which is what the LandXML and the ORD geometry carry.

Vertical: the existing ground is sampled along the alignment from the LiDAR DEM every 5 ft (bridge spans
excluded, since the bare-earth DEM has no deck there), simplified to VPIs (TOL_V ft) and given symmetric
parabolic vertical curves whose length (K x A) best fits the ground.

Usage: python src/geometry.py   (writes data/geometry.json and build/geometry_profiles.png)
"""
from __future__ import annotations

import json
import math
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import dem  # noqa: E402

def cross2(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


TOL_H = 4.0
TOL_V = 0.6
RADII = [r for r in range(100, 400, 10)] + [r for r in range(400, 2000, 25)] + [r for r in range(2000, 12001, 100)]

# Alignment name -> (OSM way ids in travel order, design speed mph, fictional description)
ALIGN = {
    "SR917_NB": ([591693407, 591693408, 28082440, 28082441], 55, "State Route 917 northbound barrel"),
    "SR917_SB": ([28082494, 1530750849, 1530750848, 28082421, 27897824, 591693406], 55, "State Route 917 southbound barrel"),
    "RAMP_A": ([563972552, 1177472838], 40, "Ramp A, northbound exit (southeast quadrant)"),
    "RAMP_B": ([1530241844, 28082416], 40, "Ramp B, northbound entrance (northeast quadrant)"),
    "RAMP_C": ([563972551, 1530241842], 40, "Ramp C, southbound exit (northwest quadrant)"),
    "RAMP_D": ([1530241843, 14447631], 40, "Ramp D, southbound entrance (southwest quadrant)"),
    "CR45": ([942948785, 925394953, 925394954, 139470114, 925394959, 925394957, 925394958, 12313099, 84232992], 45, "County Road 45"),
}
# Model limits (state plane y) for the long ways, so the alignments stop just past the work.
Y_LIMITS = {"SR917_NB": (980600, 984300), "SR917_SB": (980600, 984300), "CR45": (None, None)}
CR_LIMIT_X = (1092600, 1095200)


def chain(ids, ways):
    pts = []
    for i in ids:
        p = ways[str(i)]["pts"]
        if pts and np.hypot(*(np.array(p[-1]) - pts[-1])) < 0.5:
            p = p[::-1]
        if pts and np.hypot(*(np.array(p[0]) - pts[-1])) < 0.5:
            p = p[1:]
        elif pts:
            raise SystemExit(f"way {i} does not continue the chain ({p[0]} vs {pts[-1]})")
        pts += [tuple(q) for q in p]
    return np.array(pts, float)


def densify(p, step=2.0):
    out = [p[0]]
    for a, b in zip(p[:-1], p[1:]):
        n = max(1, int(math.ceil(np.hypot(*(b - a)) / step)))
        for k in range(1, n + 1):
            out.append(a + (b - a) * k / n)
    return np.array(out)


def dp(p, tol):
    if len(p) < 3:
        return [0, len(p) - 1]
    a, b = p[0], p[-1]
    ab = b - a
    L = np.hypot(*ab)
    d = np.abs(cross2(ab, p - a)) / L if L > 0 else np.hypot(*(p - a).T)
    k = int(np.argmax(d))
    if d[k] <= tol:
        return [0, len(p) - 1]
    left = dp(p[:k + 1], tol)
    right = dp(p[k:], tol)
    return left[:-1] + [i + k for i in right]


def clip(p, name):
    if name in ("SR917_NB", "SR917_SB"):
        y0, y1 = Y_LIMITS[name]
        keep = (p[:, 1] >= y0) & (p[:, 1] <= y1)
    elif name == "CR45":
        keep = (p[:, 0] >= CR_LIMIT_X[0]) & (p[:, 0] <= CR_LIMIT_X[1])
    else:
        return p
    idx = np.where(keep)[0]
    return p[idx[0]:idx[-1] + 1]


class HAlign:
    """Tangent / circular-curve chain from PIs and radii."""

    def __init__(self, pis, radii):
        self.pis = np.array(pis, float)
        self.radii = list(radii)
        self.elements = []   # dicts: type line/arc, start, end, (center, radius, rot), length
        self._build()

    def _build(self):
        P = self.pis
        prev = P[0]
        self.curves = []
        for i in range(1, len(P) - 1):
            R = self.radii[i - 1]
            u0 = (P[i] - P[i - 1]) / np.hypot(*(P[i] - P[i - 1]))
            u1 = (P[i + 1] - P[i]) / np.hypot(*(P[i + 1] - P[i]))
            delta = math.atan2(cross2(u0, u1), float(np.dot(u0, u1)))
            if R is None or abs(delta) < 1e-4:
                continue
            T = R * math.tan(abs(delta) / 2)
            pc, pt = P[i] - u0 * T, P[i] + u1 * T
            n = np.array([-u0[1], u0[0]]) * (1 if delta > 0 else -1)
            ctr = pc + n * R
            if np.hypot(*(pc - prev)) > 1e-6:
                self.elements.append({"type": "line", "start": prev, "end": pc, "length": float(np.hypot(*(pc - prev)))})
            self.elements.append({"type": "arc", "start": pc, "end": pt, "center": ctr, "radius": R,
                                  "rot": "ccw" if delta > 0 else "cw", "delta": delta, "length": R * abs(delta), "pi": P[i]})
            self.curves.append((i, R, T, delta))
            prev = pt
        self.elements.append({"type": "line", "start": prev, "end": P[-1], "length": float(np.hypot(*(P[-1] - prev)))})
        self.length = sum(e["length"] for e in self.elements)

    def point(self, s):
        """(x, y, azimuth unit vector) at distance s from the start."""
        s = min(max(s, 0.0), self.length)
        for e in self.elements:
            if s <= e["length"] + 1e-9:
                if e["type"] == "line":
                    u = (e["end"] - e["start"]) / max(e["length"], 1e-9)
                    return e["start"] + u * s, u
                c, R = e["center"], e["radius"]
                a0 = math.atan2(*(e["start"] - c)[::-1])
                sg = 1 if e["rot"] == "ccw" else -1
                a = a0 + sg * s / R
                pt = c + R * np.array([math.cos(a), math.sin(a)])
                u = np.array([-math.sin(a), math.cos(a)]) * sg
                return pt, u
            s -= e["length"]
        e = self.elements[-1]
        return e["end"], (e["end"] - e["start"]) / max(e["length"], 1e-9)

    def sample(self, step=2.0):
        n = int(self.length // step) + 1
        return np.array([self.point(i * step)[0] for i in range(n)] + [self.point(self.length)[0]])

    def station_offset(self, x, y, step=1.0):
        """Nearest station and offset (+ right of travel) of a point (brute force on a 1 ft sampling)."""
        ss = np.arange(0, self.length + step, step)
        pts = np.array([self.point(s)[0] for s in ss])
        k = int(np.argmin(np.hypot(pts[:, 0] - x, pts[:, 1] - y)))
        lo, hi = max(ss[k] - step, 0), min(ss[k] + step, self.length)
        for _ in range(30):
            m1, m2 = lo + (hi - lo) / 3, hi - (hi - lo) / 3
            d1 = np.hypot(*(self.point(m1)[0] - (x, y)))
            d2 = np.hypot(*(self.point(m2)[0] - (x, y)))
            lo, hi = (lo, m2) if d1 < d2 else (m1, hi)
        s = (lo + hi) / 2
        p, u = self.point(s)
        v = np.array([x, y]) - p
        off = -float(cross2(u, v))    # right of travel is positive
        return s, off


def deviation(al, pts):
    a = al.sample(2.0)
    from scipy.spatial import cKDTree
    d, _ = cKDTree(a).query(pts)
    return float(np.sqrt(np.mean(d ** 2))), float(d.max())


R_MIN = {"SR917_NB": 1000, "SR917_SB": 1000, "CR45": 300}


def fit_horizontal(p, rmin=100, tol=TOL_H):
    idx = dp(p, tol)
    pis = p[idx]
    radii = [None] * (len(pis) - 2)
    for i in range(1, len(pis) - 1):
        best = None
        # local fit: only points between the neighbouring PIs
        lo, hi = idx[i - 1], idx[i + 1]
        local = p[lo:hi + 1]
        l0, l1 = np.hypot(*(pis[i] - pis[i - 1])), np.hypot(*(pis[i + 1] - pis[i]))
        u0 = (pis[i] - pis[i - 1]) / l0
        u1 = (pis[i + 1] - pis[i]) / l1
        delta = abs(math.atan2(cross2(u0, u1), float(np.dot(u0, u1))))
        fits = []
        for R in [r for r in RADII if r >= rmin]:
            T = R * math.tan(delta / 2)
            if T > 0.5 * min(l0, l1) * (2 if i in (1, len(pis) - 2) else 1) - 1 or T > min(l0, l1) - 1:
                break
            sub = HAlign([pis[i - 1], pis[i], pis[i + 1]], [R])
            rms, mx = deviation(sub, local)
            fits.append((rms, R))
        if fits:
            b = min(f[0] for f in fits)
            best = (b, max(R for r_, R in fits if r_ <= b + 0.15))
        radii[i - 1] = best[1] if best else rmin
    # tangent lengths of adjacent curves must not overlap: shrink the larger radius if needed
    for _ in range(50):
        ok = True
        for i in range(1, len(pis) - 2):
            R0, R1 = radii[i - 1], radii[i]
            if R0 is None or R1 is None:
                continue
            L = np.hypot(*(pis[i + 1] - pis[i]))
            def T(k, R):
                a = (pis[k] - pis[k - 1]) / np.hypot(*(pis[k] - pis[k - 1]))
                b = (pis[k + 1] - pis[k]) / np.hypot(*(pis[k + 1] - pis[k]))
                return R * math.tan(abs(math.atan2(cross2(a, b), float(np.dot(a, b)))) / 2)
            if T(i, R0) + T(i + 1, R1) > L - 1:
                ok = False
                if T(i, R0) > T(i + 1, R1):
                    radii[i - 1] = max(RADII[0], int(R0 * 0.95))
                else:
                    radii[i] = max(RADII[0], int(R1 * 0.95))
        if ok:
            break
    return HAlign(pis, radii)


def fit_profile(st, z, keep):
    s, zz = st[keep], z[keep]
    pts = np.c_[s, zz]
    # VPIs by Douglas-Peucker on the ground line, then parabolic curves
    idx = dp(pts, TOL_V)
    v = pts[idx]
    # Refit VPI elevations by least squares of piecewise linear on the kept points
    A = np.zeros((len(s), len(v)))
    for j in range(len(v) - 1):
        m = (s >= v[j, 0]) & (s <= v[j + 1, 0])
        t = (s[m] - v[j, 0]) / (v[j + 1, 0] - v[j, 0])
        A[m, j] = 1 - t
        A[m, j + 1] = t
    v[:, 1] = np.linalg.lstsq(A, zz, rcond=None)[0]
    curves = []
    for j in range(1, len(v) - 1):
        g0 = (v[j, 1] - v[j - 1, 1]) / (v[j, 0] - v[j - 1, 0])
        g1 = (v[j + 1, 1] - v[j, 1]) / (v[j + 1, 0] - v[j, 0])
        room = min(v[j, 0] - v[j - 1, 0], v[j + 1, 0] - v[j, 0])
        best = (1e9, 0.0)
        for L in np.arange(0, room + 1, 10):
            e = prof_eval(v, [0.0] * (j - 1) + [L] + [0.0] * (len(v) - 2 - j), s, j)
            m = (s > v[j, 0] - room) & (s < v[j, 0] + room)
            r = float(np.sqrt(np.mean((e[m] - zz[m]) ** 2))) if m.any() else 0
            if r < best[0]:
                best = (r, float(L))
        curves.append(best[1])
    # shrink overlapping curves
    for j in range(1, len(v) - 2):
        gap = v[j + 1, 0] - v[j, 0]
        if curves[j - 1] / 2 + curves[j] / 2 > gap:
            f = gap / (curves[j - 1] / 2 + curves[j] / 2)
            curves[j - 1] = math.floor(curves[j - 1] * f / 10) * 10
            curves[j] = math.floor(curves[j] * f / 10) * 10
    return v, curves


def prof_eval(v, curves, s, only=None):
    """Elevation of the vertical alignment (VPIs v, curve lengths) at stations s."""
    s = np.asarray(s, float)
    z = np.interp(s, v[:, 0], v[:, 1])
    for j in range(1, len(v) - 1):
        if only is not None and j != only:
            continue
        L = curves[j - 1]
        if L <= 0:
            continue
        g0 = (v[j, 1] - v[j - 1, 1]) / (v[j, 0] - v[j - 1, 0])
        g1 = (v[j + 1, 1] - v[j, 1]) / (v[j + 1, 0] - v[j, 0])
        bvc = v[j, 0] - L / 2
        m = (s >= bvc) & (s <= bvc + L)
        x = s[m] - bvc
        z[m] = v[j, 1] - g0 * L / 2 + g0 * x + (g1 - g0) * x ** 2 / (2 * L)
    return z


def bridges(ways, ids):
    out = []
    for i in ids:
        w = ways[str(i)]
        if w["tags"].get("bridge") == "yes":
            out.append(np.array(w["pts"], float))
    return out


def main():
    osm = json.loads((ROOT / "data" / "osm" / "roads.json").read_text())
    ways = {w["id"]: w for w in osm["ways"]}
    z, x0, y0, c = dem.load()
    out = {"epsg": osm["epsg"], "alignments": {}}
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(len(ALIGN), 1, figsize=(14, 3 * len(ALIGN)))
    for ax, (name, (ids, speed, desc)) in zip(axs, ALIGN.items()):
        p = clip(densify(chain(ids, ways)), name)
        h = fit_horizontal(p, R_MIN.get(name, 100), 6.0 if name.startswith(('SR917', 'RAMP')) else TOL_H)
        rms, mx = deviation(h, p)
        st = np.arange(0, h.length, 5.0)
        xy = np.array([h.point(s)[0] for s in st])
        zg = dem.sample(xy[:, 0], xy[:, 1], z, x0, y0, c)
        keep = np.ones(len(st), bool)
        for b in bridges(ways, ids):
            for q in b:
                s_b, off = h.station_offset(*q)
                if abs(off) < 40:
                    pass
            sb = sorted(h.station_offset(*q)[0] for q in b)
            keep &= ~((st > sb[0] - 25) & (st < sb[-1] + 25))
        v, vc = fit_profile(st, zg, keep)
        zp = prof_eval(v, vc, st)
        vrms = float(np.sqrt(np.mean((zp[keep] - zg[keep]) ** 2)))
        print(f"{name}: L={h.length:7.1f} ft, {len(h.curves)} curves R={[c_[1] for c_ in h.curves]}, "
              f"trace rms {rms:.2f} max {mx:.2f} ft; profile {len(v)} VPIs, rms {vrms:.2f} ft")
        out["alignments"][name] = {
            "description": desc, "design_speed_mph": speed, "osm_ways": ids,
            "pis": h.pis.round(3).tolist(), "radii": h.radii, "length": round(h.length, 3),
            "vpis": v.round(3).tolist(), "vcurves": vc, "trace_rms_ft": round(rms, 2), "trace_max_ft": round(mx, 2),
            "profile_rms_ft": round(vrms, 2),
            "bridge_stations": [[round(min(h.station_offset(*q)[0] for q in b), 1), round(max(h.station_offset(*q)[0] for q in b), 1)] for b in bridges(ways, ids)],
        }
        ax.plot(st, zg, color="0.6", lw=0.8, label="existing ground (LiDAR)")
        ax.plot(st[~keep], zg[~keep], "r.", ms=1)
        ax.plot(st, zp, "b", lw=1, label="design profile")
        ax.set_title(name, fontsize=9)
    plt.tight_layout()
    (ROOT / "build").mkdir(exist_ok=True)
    plt.savefig(ROOT / "build" / "geometry_profiles.png", dpi=90)
    (ROOT / "data" / "geometry.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
