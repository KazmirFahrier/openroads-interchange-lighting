"""Lay out the 11 plan sheets (ANSI D, 34 x 22 in., units inches) as JSON for py/build_sheets.py.

Plan sheets 04 to 06 (and the fiber strip on sheet 10) reference the 2D models "Lighting Plan" and "Existing
Contours" of SR917_CR45_Lighting.dgn through the named boundaries made by plan_json.py: the window's center,
rotation and 1 in. = 50 ft scale, clipped to the plan viewport. Their labels are placed here, on the sheet,
reading left to right, clear of the plan linework and of each other. Tables, schedules, sections and details
are drawn from the same calculations (calcs/out/*) that the model and the quantities came from.
"""
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from shapely.geometry import LineString, Point, Polygon, box as sbox
from shapely.strtree import STRtree

ROOT = Path(__file__).resolve().parents[1]
for p in ("src", "calcs", "ord"):
    sys.path.insert(0, str(ROOT / p))
import clash as C  # noqa: E402
import lighting as LT  # noqa: E402
import model as M  # noqa: E402
import network as N  # noqa: E402
import plan_json as PJ  # noqa: E402
import quantities as Q  # noqa: E402

W, H = 34.0, 22.0
DGN = r"C:\Users\a\Documents\ORD-Interchange\dgn"
PLAN_FILE = "SR917_CR45_Lighting.dgn"
CHAR = 0.76                     # average width of a capital letter / text height (Arial at 0.85 width factor; checked in OpenRoads)
OUT = ROOT / "ord" / "json"

LEVELS = {   # name: (color, weight, line style, description)
    "SHT-BORDER": (0, 4, 0, "Sheet border and title block frame"),
    "SHT-TITLE": (0, 2, 0, "Titles"),
    "SHT-TEXT": (0, 0, 0, "Notes and table text"),
    "SHT-TABLE": (0, 1, 0, "Table rules and viewport frames"),
    "SHT-LABEL": (0, 0, 0, "Plan labels"),
    "SHT-LEADER": (0, 0, 0, "Plan label leaders"),
    "SHT-DETAIL": (0, 2, 0, "Detail linework"),
    "SHT-DIM": (0, 0, 0, "Dimensions and section grids"),
    "SHT-HIDDEN": (0, 0, 2, "Hidden lines"),
    "SHT-CL": (0, 0, 4, "Centerlines and baselines"),
    "SHT-LTG": (6, 2, 0, "Lighting symbols and details"),
    "SHT-LTG-COND": (6, 1, "NYS Lighting Conduit", "Lighting conduit"),
    "SHT-LTG-BORE": (6, 4, 0, "Trenchless crossing"),
    "SHT-LTG-HID": (6, 1, 2, "Underdeck luminaire, conduit on structure"),
    "SHT-ITS": (5, 2, 0, "CCTV symbols and details"),
    "SHT-ITS-FIB": (5, 1, "NYS Fiber Conduit", "Fiber conduit"),
    "SHT-EXIST": (8, 1, 0, "Existing features"),
    "SHT-EXIST-LT": (9, 0, 0, "Existing contours"),
    "SHT-EXIST-OH": (8, 1, 3, "Existing overhead line"),
    "SHT-EXIST-UG": (8, 1, 2, "Existing underground line"),
    "SHT-GROUND": (8, 1, 2, "Existing ground in sections"),
    "SHT-BOUNDARY": (3, 0, 3, "Named boundaries"),
}
TITLES = ["TITLE SHEET", "GENERAL NOTES AND LEGEND", "ESTIMATE OF QUANTITIES",
          "LIGHTING AND ITS PLAN - SOUTH GORES AND CCTV", "LIGHTING AND ITS PLAN - CR 45 AND RAMP TERMINALS",
          "LIGHTING AND ITS PLAN - NORTH GORES", "CIRCUIT DIAGRAMS AND SCHEDULES", "SERVICE AND CONTROL DETAILS",
          "POLE PLACEMENT SECTIONS", "CONDUIT, PULL BOX AND CAMERA DETAILS", "STANDARD SHEET REFERENCES"]
SCALES = ["NONE", "NONE", "NONE", '1" = 50\'', '1" = 50\'', '1" = 50\'', "NONE", "AS NOTED", '1" = 10\'',
          "AS NOTED", "NONE"]
NAMES = {k: v.upper() for k, v in M.NAMES.items()}


def sheet_title(t):
    """Title case for sheet model names and bookmarks, with small words in lower case."""
    small = ("AND", "OF", "-")
    return " ".join(w.lower() if w in small and i else ("CR" if w == "CR" else ("ITS" if w == "ITS" else ("CCTV" if w == "CCTV" else w.capitalize())))
                    for i, w in enumerate(t.replace(",", "").split()))


def sta(s):
    return f"{int(s // 100)}+{s % 100:05.2f}"


def off(o):
    return f"{abs(o):.1f}' {'RT' if o >= 0 else 'LT'}"


def tw(s, h):
    return CHAR * h * len(s)


NB = "\u00a0"
GLUE = [(re.compile(r"\b(SR|CR|STA|Sheet|sheet|SHEET|Sheets|sheets|No\.|NO\.|Ramp|RAMP|Gore|GORE|Type|TYPE) (\d|[A-D]\b)"), r"\1" + NB + r"\2"),
        (re.compile(r"(\d[\d,.]*) (ft|in\.|A|V|W|LF|mph|VA|lm|lux|fc|EACH|%)(?=[\s,.;:)/]|$)"), r"\1" + NB + r"\2")]


def glue(t):
    for rx, sub in GLUE:
        t = rx.sub(sub, t)
    return t


class Sheet:
    def __init__(self, n):
        self.n, self.el, self.refs = n, [], []

    def line(self, a, b, lv="SHT-DETAIL"):
        self.el.append({"t": "line", "lv": lv, "p": [[round(a[0], 4), round(a[1], 4)], [round(b[0], 4), round(b[1], 4)]]})

    def lstr(self, pts, lv="SHT-DETAIL"):
        pts = [[round(float(x), 4), round(float(y), 4)] for x, y in pts]
        if len(pts) >= 2:
            self.el.append({"t": "lstr" if len(pts) > 2 else "line", "lv": lv, "p": pts})

    def shape(self, pts, lv="SHT-DETAIL"):
        self.el.append({"t": "shape", "lv": lv, "p": [[round(float(x), 4), round(float(y), 4)] for x, y in pts]})

    def rect(self, x0, y0, x1, y1, lv="SHT-TABLE"):
        self.shape([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], lv)

    def circle(self, c, r, lv="SHT-DETAIL"):
        self.el.append({"t": "circle", "lv": lv, "c": [round(c[0], 4), round(c[1], 4)], "r": r})

    def arc(self, c, r, a0, a1, lv="SHT-DETAIL"):
        self.el.append({"t": "arc", "lv": lv, "c": [round(c[0], 4), round(c[1], 4)], "r": r, "a0": a0, "a1": a1})

    def text(self, s, x, y, h=0.1, j="MIDDLE_LEFT", lv="SHT-TEXT", rot=0.0):
        s = str(s)
        if s.strip():
            h = max(h, 0.08)
            self.el.append({"t": "text", "lv": lv, "p": [round(x, 4), round(y, 4)], "h": h, "s": s, "j": j, "rot": round(rot, 3)})

    def table(self, x, y, widths, rows, h=0.1, rh=0.24, head=True, left=(), right=(), center=()):
        """Rows of strings; the first row is the header. Numeric cells are right-aligned unless their column is
        in `left`; columns in `right` always are, columns in `center` are centered. Returns the bottom y."""
        tw_ = sum(widths)
        y0 = y
        self.line((x, y), (x + tw_, y), "SHT-TABLE")
        for i, r in enumerate(rows):
            cx = x
            for ci, (w, c) in enumerate(zip(widths, r)):
                c = str(c)
                num = ci in right or (ci not in left and re.fullmatch(r"[-$]?[\d,]+(\.\d+)?%?", c.strip() or "x") is not None)
                if i == 0 and head:
                    self.text(c, cx + w / 2, y - rh / 2, h * 1.05, "MIDDLE_CENTER", "SHT-TITLE" if False else "SHT-TEXT")
                elif ci in center:
                    self.text(c, cx + w / 2, y - rh / 2, h, "MIDDLE_CENTER")
                elif num:
                    self.text(c, cx + w - 0.07, y - rh / 2, h, "MIDDLE_RIGHT")
                else:
                    self.text(c, cx + 0.07, y - rh / 2, h)
                cx += w
            y -= rh
            self.line((x, y), (x + tw_, y), "SHT-BORDER" if (i == 0 and head) else "SHT-TABLE")
        cx = x
        for w in [0] + list(widths):
            cx += w
            self.line((cx, y0), (cx, y), "SHT-TABLE")
        return y

    def ref(self, model, scale, at, ref_c, rot, clip_wh):
        """Reference a model of the plan file: world point ref_c (ft) lands on sheet point at (in.), world bearing
        rot reads left to right, clipped to a clip_wh rectangle centered on at."""
        self.refs.append({"file": f"{DGN}\\{PLAN_FILE}", "model": model, "scale": scale, "at": [round(at[0], 4), round(at[1], 4)],
                          "ref": [round(ref_c[0], 3), round(ref_c[1], 3)], "rot": rot, "clip": [round(clip_wh[0], 4), round(clip_wh[1], 4)]})

    def frame(self):
        self.rect(0, 0, W, H, "SHT-TABLE")
        self.rect(1.5, 0.5, W - 0.5, H - 0.5, "SHT-BORDER")
        x0, x1, y0, y1 = 21.0, W - 0.5, 0.5, 3.1
        self.rect(x0, y0, x1, y1, "SHT-BORDER")
        self.line((x0, 2.35), (x1, 2.35), "SHT-TABLE")
        self.line((x0, 1.25), (x1, 1.25), "SHT-TABLE")
        self.line((30.4, y0), (30.4, 2.35), "SHT-TABLE")
        self.text("SR 917 / CR 45 INTERCHANGE - HIGHWAY LIGHTING AND CCTV", x0 + 0.15, 2.85, 0.14, lv="SHT-TITLE")
        self.text("NEW YORK STATE (FICTIONAL ROUTE NAMES ON REAL NYS LIDAR TERRAIN)  |  PORTFOLIO PROJECT - NOT FOR CONSTRUCTION", x0 + 0.15, 2.55, 0.085)
        t = TITLES[self.n - 1]
        self.text(t, x0 + 0.15, 1.85, 0.2 if len(t) < 40 else 0.16, lv="SHT-TITLE")
        self.text("SCALE: " + SCALES[self.n - 1], x0 + 0.15, 1.45, 0.1)
        self.text("DESIGN: NYSDOT HDM CH. 12 + STD. SPEC. 670/683, IES RP-8-22, AASHTO RLDG 2018, NEC 2023", x0 + 0.15, 1.0, 0.085)
        self.text("PREPARED BY: K. FAHRIER (EIT CANDIDATE)   OPENROADS DESIGNER 2026 (26.00.01.118)   DATE: 12/2026", x0 + 0.15, 0.75, 0.085)
        self.text("SHEET", 31.95, 2.1, 0.1, "MIDDLE_CENTER")
        self.text(f"{self.n:02d}", 31.95, 1.55, 0.36, "MIDDLE_CENTER", lv="SHT-TITLE")
        self.text(f"OF {len(TITLES):02d}", 31.95, 0.95, 0.12, "MIDDLE_CENTER")
        self.text(f"SN-{self.n:02d}", 31.95, 0.7, 0.09, "MIDDLE_CENTER")

    def north(self, x, y, ang=90.0, size=0.5):
        """North arrow at (x, y), pointing at paper angle ang (degrees)."""
        a = math.radians(ang)
        u, v = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
        c = np.array([x, y])
        tip, tail = c + u * size, c - u * size * 0.6
        self.shape([tip, c - u * size * 0.6 + v * size * 0.35, c - u * size * 0.25, c - u * size * 0.6 - v * size * 0.35], "SHT-DETAIL")
        self.line(tail, c - u * size * 0.25, "SHT-DETAIL")
        n = c + u * (size + 0.22)
        self.text("N", n[0], n[1], 0.2, "MIDDLE_CENTER", "SHT-TITLE")

    def scalebar(self, x, y, ft_per_in, total_in=2.0, label=None):
        self.line((x, y), (x + total_in, y), "SHT-DETAIL")
        for k in range(5):
            xx = x + total_in * k / 4
            self.line((xx, y - 0.05), (xx, y + 0.05), "SHT-DETAIL")
            self.text(f"{ft_per_in * total_in * k / 4:g}", xx, y + 0.16, 0.08, "MIDDLE_CENTER")
        self.rect(x, y - 0.03, x + total_in / 4, y + 0.03, "SHT-DETAIL")
        self.rect(x + total_in / 2, y - 0.03, x + total_in * 3 / 4, y + 0.03, "SHT-DETAIL")
        self.text(label or f'SCALE 1" = {ft_per_in:g}\'  (FEET)', x + total_in / 2, y - 0.2, 0.09, "MIDDLE_CENTER")


def notes(s, x, y, title, lines, h=0.1, step=0.2, wrap=100, num=True):
    if title:
        s.text(title, x, y, 0.15, lv="SHT-TITLE")
        y -= 0.36
    for i, ln in enumerate(lines, 1):
        words, cur, rows = [w for w in glue(ln).split(" ") if w], "", []
        for w in words:
            if len(cur) + len(w) + 1 > wrap:
                rows.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        rows.append(cur)
        for k, r in enumerate(rows):
            if num and k == 0:
                s.text(f"{i}.", x, y, h)
            s.text(r.replace(NB, " "), x + (0.3 if num else 0.0), y, h)
            y -= step
        y -= 0.05
    return y


# ---------------------------------------------------------------- data
class Data:
    def __init__(self):
        self.lay = json.loads((ROOT / "calcs/out/layout_final.json").read_text())
        self.net = json.loads((ROOT / "calcs/out/network.json").read_text())
        self.plan = json.loads((OUT / "plan.json").read_text())
        self.model = json.loads((OUT / "model.json").read_text())
        self.est = list(csv.DictReader(open(ROOT / "calcs/out/estimate.csv")))
        self.tot = [(r["line"], int(r["amount"])) for r in csv.DictReader(open(ROOT / "calcs/out/estimate_totals.csv"))]
        self.warr = json.loads((ROOT / "calcs/out/warrants.json").read_text())
        self.clash = json.loads((ROOT / "calcs/out/clash.json").read_text())
        self.A = M.aligns()
        self.poles = {p["id"]: p for p in self.lay["poles"]}
        self.nodes = {n["id"]: n for n in self.net["nodes"]}
        self.ckt = {}
        for c in self.net["circuits"] + [self.net["camera_circuit"]]:
            for m in c["members"]:
                self.ckt[m] = c["id"]
        self.drain_type = {p["id"]: p["type"].upper() for p in C.drainage()[0]}
        self.elements_per_item = Counter()
        for e in self.model["files"]["lighting"]:
            for it in e.get("items", []):
                self.elements_per_item[it["PayItem"] if isinstance(it, dict) else it[0]] += 1


# ---------------------------------------------------------------- plan sheets
def xf(center, rot, at, scale):
    a = math.radians(rot)
    c, s_ = math.cos(a), math.sin(a)

    def f(x, y):
        dx, dy = x - center[0], y - center[1]
        return (at[0] + (dx * c + dy * s_) / scale, at[1] + (-dx * s_ + dy * c) / scale)
    return f


def paper_dir(rot, ux, uy):
    a = math.radians(rot)
    return (ux * math.cos(a) + uy * math.sin(a), -ux * math.sin(a) + uy * math.cos(a))


def upright(deg):
    deg = (deg + 180) % 360 - 180
    if deg > 90:
        deg -= 180
    if deg <= -90:
        deg += 180
    return deg


class Labeler:
    """Places labels (boxes of text lines) around anchors, clear of the plan linework, other labels and the
    viewport edge; draws a leader when the label sits away from its symbol."""

    def __init__(self, sheet, view, obstacles):
        self.s, self.view = sheet, view
        self.obs = [g for g in obstacles if not g.is_empty]
        self.tree = STRtree(self.obs)
        self.placed = []
        self.missed = []

    def hits(self, g, pad):
        gg = g.buffer(pad) if pad else g
        if not self.view.contains(gg):
            return True
        for b in self.placed:
            if b.intersects(gg):
                return True
        for i in self.tree.query(gg):
            if self.obs[i].intersects(gg):
                return True
        return False

    DIRS = (0, 180, 45, 135, -45, -135, 90, -90, 22.5, 157.5, -22.5, -157.5, 67.5, 112.5, -67.5, -112.5)
    DISTS = (0.04, 0.1, 0.18, 0.28, 0.4, 0.55, 0.75, 1.0, 1.3, 1.65, 2.0, 2.5, 3.0)

    def put(self, anchor, lines, hs, r0=0.05, dists=None, required=True, lv="SHT-LABEL", pad=0.025, leader_min=0.1):
        """Try 16 directions at growing distances; the first spot clear of linework, labels and leaders wins.
        A label that finds no clear spot goes where it overlaps least, and is reported."""
        dists = dists or self.DISTS
        wid = max(tw(t, h) for t, h in zip(lines, hs))
        gap = [0.45 * h for h in hs]
        ht = sum(hs) + sum(gap[1:])
        ax, ay = anchor
        best = None
        for d in dists:
            for deg in self.DIRS:
                a = math.radians(deg)
                cx, cy = math.cos(a), math.sin(a)
                if deg in (0, 180):          # beside the symbol, centered on it
                    mx, my = ax + math.copysign(r0 + d + wid / 2, cx), ay
                elif deg in (90, -90):       # above or below, centered on it
                    mx, my = ax, ay + math.copysign(r0 + d + ht / 2, cy)
                else:                        # the label's nearest corner at r0 + d along the direction
                    mx = ax + cx * (r0 + d) + math.copysign(wid / 2, cx)
                    my = ay + cy * (r0 + d) + math.copysign(ht / 2, cy)
                bx = sbox(mx - wid / 2, my - ht / 2, mx + wid / 2, my + ht / 2)
                ld = None
                if d >= leader_min:
                    near = bx.exterior.interpolate(bx.exterior.project(Point(ax, ay)))
                    vx, vy = near.x - ax, near.y - ay
                    L = math.hypot(vx, vy)
                    if L > r0 + 0.06:
                        ld = LineString([(ax + vx / L * r0, ay + vy / L * r0), (near.x - vx / L * 0.03, near.y - vy / L * 0.03)])
                if not self.hits(bx, pad) and (ld is None or not any(b.intersects(ld) for b in self.placed)):
                    self.emit(bx, lines, hs, gap, lv, ld)
                    return True
                if required and self.view.contains(bx):
                    sc = self.score(bx) + d * 0.5
                    if best is None or sc < best[0]:
                        best = (sc, bx, ld)
        if required and best is not None:
            self.missed.append(lines[0])
            self.emit(best[1], lines, hs, gap, lv, best[2])
        return False

    def score(self, bx):
        n = sum(3 for b in self.placed if b.intersects(bx))
        n += sum(1 for i in self.tree.query(bx) if self.obs[i].intersects(bx))
        return n

    def emit(self, bx, lines, hs, gap, lv, ld=None):
        if ld is not None:
            self.s.lstr(list(ld.coords), "SHT-LEADER")
            self.placed.append(ld.buffer(0.01))
        x0, y0, x1, y1 = bx.bounds
        y = y1
        for i, (t, h) in enumerate(zip(lines, hs)):
            y -= h / 2 + (gap[i] if i else 0.0)
            self.s.text(t, x0, y, h, "MIDDLE_LEFT", lv)
            y -= h / 2
        self.placed.append(bx)

    def put_along(self, p, ang, text, h, lv="SHT-LABEL", side=0.1, pad=0.02):
        """Text rotated along a line through p at paper angle ang, centered, offset `side` to its left."""
        a = math.radians(ang)
        u, v = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
        c = np.array(p) + v * (side + h / 2)
        w = tw(text, h)
        poly = Polygon([c - u * w / 2 - v * h / 2, c + u * w / 2 - v * h / 2, c + u * w / 2 + v * h / 2, c - u * w / 2 + v * h / 2])
        if self.hits(poly, pad):
            return False
        self.s.text(text, c[0], c[1], h, "MIDDLE_CENTER", lv, rot=ang)
        self.placed.append(poly)
        return True


def plan_obstacles(D, f, view):
    obs = []
    for e in D.plan["elements"]:
        if e["lv"] in ("PL-Boundary", "PL-Bridge-Girder"):
            continue
        if e["t"] == "circle":
            c = f(*e["c"])
            if view.contains(Point(c)):
                obs.append(Point(c).buffer(max(e["r"] / PJ.SCALE, 0.04)))
            continue
        pts = [f(*q) for q in e["p"]] + ([f(*e["p"][0])] if e["t"] == "shape" else [])
        g = LineString(pts)
        if g.intersects(view):
            obs.append(g.intersection(view.buffer(0.5)))
    return obs


def station_labels(L, D, f, inside, h=0.08, only=None):
    """Station numbers at the 100 ft ticks, along the baseline just past each tick, inside the lanes."""
    for t in D.plan["ticks"]:
        if only and t["align"] not in only:
            continue
        p0 = np.array(f(t["x"], t["y"]))
        if not inside(p0, 0.35):
            continue
        a_ = D.A[t["align"]]
        s1 = t["sta"] + 5 if t["sta"] + 5 <= a_.length else t["sta"] - 5
        p1 = np.array(f(*a_.xy(s1)))
        d = (p1 - p0) if s1 > t["sta"] else (p0 - p1)
        ang = upright(math.degrees(math.atan2(d[1], d[0])))
        u = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
        lbl = f"{t['sta'] // 100}+00"
        w_ = tw(lbl, h)
        for along in (0.05 + w_ / 2, -(0.05 + w_ / 2)):
            if L.put_along(tuple(p0 + u * along), ang, lbl, h, side=0.035, pad=0.012):
                break


def plan_sheet(s, D, w, others):
    f = xf(w["center"], w["rot"], PJ.VIEW_C, PJ.SCALE)
    cw, ch = PJ.VIEW_W - 0.06, PJ.VIEW_H - 0.06
    for model in ("Existing Contours", "Lighting Plan"):
        s.ref(model, PJ.SCALE, PJ.VIEW_C, w["center"], w["rot"], (cw, ch))
    x0, y0, x1, y1 = PJ.VIEW
    s.rect(x0, y0, x1, y1, "SHT-TABLE")
    view = sbox(x0 + 0.06, y0 + 0.06, x1 - 0.06, y1 - 0.06)
    L = Labeler(s, view, plan_obstacles(D, f, view))
    own = set(w["items"])
    inside = lambda q, m=0.15: x0 + m < q[0] < x1 - m and y0 + m < q[1] < y1 - m
    # light standards and underdeck luminaires (this sheet's own first, then any of the next sheet's that show)
    for mine in (True, False):
        for p in D.lay["poles"]:
            if (p["id"] in own) != mine:
                continue
            a = f(p["x"], p["y"]) if p["kind"] == "pole" else f(p["lum_x"], p["lum_y"])
            if not inside(a):
                continue
            ck = D.ckt.get(p["id"], "")
            where = f"{NAMES[p['align']]} STA {sta(p['sta'])}, {off(p['off'])}"
            if p["kind"] == "pole":
                L.put(a, [f"{p['id']}  CKT {ck}", where], [0.1, 0.08], r0=0.06, required=mine)
            else:
                L.put(a, [f"{p['id']} UNDERDECK LUMINAIRE", f"CKT {ck}  {where}"], [0.1, 0.08], r0=0.06, required=mine)
    # services, camera
    for n in D.net["nodes"]:
        a = f(n["x"], n["y"])
        if n["kind"] == "service" and inside(a):
            L.put(a, [f"{n['id']} SERVICE AND CABINET", "120/240 V, 1 PH, 3 W (SHEET 08)",
                      f"{NAMES[n['align']]} STA {sta(n['sta'])}, {off(n['off'])}"], [0.1, 0.08, 0.08], r0=0.08, required=n["id"] in own)
    cid, cal, csta, coff = N.CAMERA
    a = f(*D.A[cal].xy(csta, coff))
    if inside(a):
        L.put(a, [f"{cid} CAMERA POLE, 40 FT (SHEET 10)", f"{NAMES[cal]} STA {sta(csta)}, {off(coff)}"], [0.1, 0.08], r0=0.08,
              required=cid in own)
    # trenchless crossings and conduit on structure
    for e in D.plan["elements"]:
        tg = e.get("tag") or ""
        if tg.startswith("BORE:"):
            g = LineString([f(*q) for q in e["p"]])
            q = g.interpolate(0.5, normalized=True)
            if inside((q.x, q.y)):
                L.put((q.x, q.y), ["TRENCHLESS CROSSING", f"3\" HDPE, {g.length * PJ.SCALE:.0f} LF"], [0.08, 0.08], r0=0.03)
        elif tg.startswith("STR:"):
            g = LineString([f(*q) for q in e["p"]])
            q = g.interpolate(0.5, normalized=True)
            if inside((q.x, q.y)):
                L.put((q.x, q.y), ["1\" GALV. STEEL CONDUIT", "ON STRUCTURE (670.2002)"], [0.08, 0.08], r0=0.02)
    for d, nm in zip(PJ.decks(), LT.DECK_NAMES):
        c = d["slab"].centroid
        a = f(c.x, c.y)
        if inside(a):
            L.put(a, [f"EX. {nm.upper()}", "OVER CR 45"], [0.09, 0.09], r0=0.02, dists=(0.3, 0.45, 0.6, 0.8, 1.0, 1.3, 1.65, 2.0, 2.5, 3.0))
    # junction and structure pull boxes (each light standard's own pull box is not labeled; see the notes)
    for n in D.net["nodes"]:
        if n["kind"] != "pullbox" or n.get("serves"):
            continue
        a = f(n["x"], n["y"])
        if inside(a):
            L.put(a, [n["id"]], [0.08], r0=0.05)
    for k, h_ in enumerate(D.net["fiber"]["handholes"], 1):
        a = f(*h_)
        if inside(a):
            L.put(a, [f"HH-{k} FIBER HANDHOLE"], [0.08], r0=0.06)
    # existing features
    for e in D.plan["existing"]:
        a = f(e["x"], e["y"])
        if not inside(a):
            continue
        if e["kind"] == "pipe":
            L.put(a, [f"{e['id']} EX. {D.drain_type.get(e['id'], 'PIPE')}"], [0.08], r0=0.03, required=False)
        elif e["kind"] == "fiber_pb":
            L.put(a, ["EX-FPB EXISTING COUNTY FIBER PULL BOX (ASSUMED)"], [0.08], r0=0.06)
    # overhead line, underground section, fiber: one label each where it shows
    for tag, text_ in (("EX-OH", "EX. OVERHEAD 120/240 V LINE ON WOOD POLES (ASSUMED)"),
                       ("EX-UG-1", "EX. UNDERGROUND SECTION UNDER THE BRIDGES (ASSUMED)"),
                       ("FIBER", "FIBER CONDUIT: 2\" RPC, 12-FIBER CABLE (683.92201208)")):
        done = False
        for e in D.plan["elements"]:
            if e.get("tag") != tag or done:
                continue
            ln = LineString([f(*q) for q in e["p"]]).intersection(view.buffer(-0.6))
            for g in getattr(ln, "geoms", [ln]):
                if done or g.is_empty or g.geom_type != "LineString" or g.length < 0.8:
                    continue
                for fr in (0.5, 0.3, 0.7, 0.15, 0.85):
                    q = g.interpolate(fr, normalized=True)
                    if L.put((q.x, q.y), [text_], [0.08], r0=0.02, required=False, dists=(0.1, 0.25, 0.4, 0.6, 0.8)):
                        done = True
                        break
    # circuits on the conduit runs
    for r in D.net["runs"]:
        g = LineString([f(*q) for q in r["xy"]])
        if g.length < 1.0:
            continue
        for fr in (0.5, 0.35, 0.65):
            q = g.interpolate(fr, normalized=True)
            if inside((q.x, q.y)) and L.put((q.x, q.y), [", ".join(r["circuits"]) or "SPARE"], [0.08], r0=0.02, required=False,
                                            dists=(0.04, 0.1, 0.18), leader_min=0.15):
                break
    # other sheets' windows (their named boundaries show in the plan model)
    for o in others:
        ring = LineString([f(*q) for q in o["corners"] + [o["corners"][0]]]).intersection(view.buffer(-0.4))
        for g in getattr(ring, "geoms", [ring]):
            if g.is_empty or g.geom_type != "LineString" or g.length < 2:
                continue
            for fr in (0.5, 0.35, 0.65, 0.2, 0.8):
                q, q2 = g.interpolate(fr, normalized=True), g.interpolate(min(1, fr + 0.01), normalized=True)
                ang = upright(math.degrees(math.atan2(q2.y - q.y, q2.x - q.x)))
                if L.put_along((q.x, q.y), ang, f"LIMIT OF SHEET {o.get('n', 10):02d}", 0.1, side=0.06):
                    break
            break
    # baseline names and station labels
    for k, a_ in D.A.items():
        for sx in np.arange(150, a_.length - 100, 30):
            p0 = f(*a_.xy(sx))
            if not inside(p0, 1.2):
                continue
            p1 = f(*a_.xy(sx + 5))
            ang = upright(math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0])))
            if L.put_along(p0, ang, f"{NAMES[k]} BASELINE", 0.11, side=0.05):
                break
    station_labels(L, D, f, inside)
    # notes, north arrow, scale
    notes(s, 1.9, 3.0, None, [
        "Light standard, luminaire and circuit data: schedule on sheet 07. Conduit and cable for each run: schedule on sheet 08. Circuits shown on each run.",
        "Each light standard has a lighting pull box (670.3006) 3 ft behind it, on the side away from the road; those pull boxes are not labeled.",
        "Stations and offsets locate the center of the light standard foundation (the luminaire for underdeck units) from the baseline named; RT/LT looking up station.",
        "Existing drainage, power and fiber are from the existing-features model and are assumed for this exercise. Locate all utilities before excavation (Dig Safely New York, 811).",
        f"Plan view: references to the OpenRoads plan models \"Lighting Plan\" and \"Existing Contours\" (2 ft, NYS LiDAR) in SR917_CR45_Lighting.dgn, clipped to named boundary \"{w['name']}\".",
    ], 0.085, 0.165, 150)
    s.north(19.9, 1.85, 90.0 - w["rot"], 0.45)
    s.scalebar(16.2, 0.95, PJ.SCALE, 2.0)
    return L


# ---------------------------------------------------------------- sheet 1
def title_sheet(s, D):
    s.text("STATE OF NEW YORK - PORTFOLIO DESIGN EXERCISE", 17.5, 20.85, 0.2, "MIDDLE_CENTER", "SHT-TITLE")
    s.text("SR 917 / CR 45 DIAMOND INTERCHANGE", 17.5, 20.15, 0.5, "MIDDLE_CENTER", "SHT-TITLE")
    s.text("PARTIAL INTERCHANGE LIGHTING, UNDERPASS LIGHTING AND CCTV CAMERA WITH FIBER CONNECTION", 17.5, 19.5, 0.24, "MIDDLE_CENTER", "SHT-TITLE")
    s.text("FICTIONAL ROUTE NAMES ON REAL NYS LIDAR TERRAIN  |  NOT FOR CONSTRUCTION  |  MODELED IN OPENROADS DESIGNER 2026", 17.5, 19.05, 0.12, "MIDDLE_CENTER")
    # overview: the plan model at 1" = 250', north up, with the sheet windows (named boundaries)
    sc = 250.0
    allc = [q for w_ in D.plan["windows"] + [D.plan["strip"]] for q in w_["corners"]]
    xs, ys = [q[0] for q in allc], [q[1] for q in allc]
    c = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    ww, hh = (max(xs) - min(xs)) / sc + 0.3, (max(ys) - min(ys)) / sc + 0.3
    at = (2.0 + ww / 2, 3.6 + hh / 2)
    s.ref("Lighting Plan", sc, at, c, 0.0, (ww, hh))
    s.rect(at[0] - ww / 2, at[1] - hh / 2, at[0] + ww / 2, at[1] + hh / 2, "SHT-TABLE")
    f = xf(c, 0.0, at, sc)
    for w_ in D.plan["windows"] + [D.plan["strip"]]:
        q = f(*w_["center"])
        nm = w_["name"].split(" - ")[0].upper()
        s.text(nm, q[0], q[1], 0.12, "MIDDLE_CENTER", "SHT-TITLE")
    frame_in = lambda q: abs(q[0] - at[0]) < ww / 2 - 0.45 and abs(q[1] - at[1]) < hh / 2 - 0.3
    for k, nm_, ends in (("SR917_SB", "SR 917", (-1,)), ("SR917_NB", "SR 917", (0,)), ("CR45", "CR 45", (0, -1))):
        a_ = D.A[k]
        qs = [f(*a_.xy(sx)) for sx in np.arange(0, a_.length, 20.0)]
        qs = [q for q in qs if frame_in(q)]
        for e_ in ends:
            q = qs[e_]
            s.text(nm_, q[0] + (0.42 if k == "SR917_NB" else -0.42 if k == "SR917_SB" else 0.0),
                   q[1] + (0.22 if k == "CR45" else 0.0), 0.12, "MIDDLE_CENTER", "SHT-TITLE")
    s.text('PROJECT OVERVIEW AND SHEET LAYOUT  1" = 250\'', 2.0, at[1] + hh / 2 + 0.25, 0.14, lv="SHT-TITLE")
    s.north(at[0] + ww / 2 - 0.5, at[1] + hh / 2 - 0.9, 90.0, 0.35)
    rows = [["SHEET", "TITLE", "SCALE"]] + [[f"{i:02d}", t, sc_] for i, (t, sc_) in enumerate(zip(TITLES, SCALES), 1)]
    x = 11.6
    s.text("INDEX OF SHEETS", x, 18.35, 0.16, lv="SHT-TITLE")
    s.table(x, 18.1, [0.8, 7.2, 1.2], rows, 0.1, 0.27, left=(0,), center=(0, 2))
    zones = D.lay["zones"]
    worst = {t: min((z["avg_lux"] / z["target_lux"], n) for n, z in zones.items() if z["type"] == t) for t in ("gore", "terminal", "cr", "underpass")}
    vmax = max(c_["vd_pct"] for c_ in D.net["circuits"])
    lum = Counter(p["lum"] for p in D.lay["poles"])
    pl = [q for q in D.lay["poles"] if q.get("kind", "pole") == "pole"]
    crit = [["DESIGN ELEMENT", "VALUE"],
            ["SR 917 (MAINLINE)", "4-LANE DIVIDED, 2 x 12 FT LANES PER BARREL, 55 MPH, AADT 32,000"],
            ["CR 45 (CROSSROAD)", "2 LANES, 11 FT LANES, 5 FT SHOULDERS, AADT 9,000"],
            ["RAMPS A / B / C / D", "AADT 6,000 / 4,000 / 4,000 / 6,000, 1 LANE"],
            ["WARRANT (AASHTO RLDG)", "PARTIAL INTERCHANGE LIGHTING: PIL-1 RAMP ADT 20,000, PIL-2 THROUGH ADT 32,000 (MET)"],
            ["SCOPE", "4 GORES, 2 RAMP TERMINALS, CR 45 BETWEEN THEM, 2 UNDERPASSES"],
            ["CRITERIA (IES RP-8-22)", "GORES 9 LUX, 3:1; TERMINALS 12 LUX, 4:1; CR 45 AND UNDERPASSES 6 LUX, 4:1 (AVG, AVG/MIN)"],
            ["ILLUMINANCE, POINT BY POINT", "ALL 9 ZONES MEET; LOWEST AVERAGE / TARGET: " + ", ".join(f"{n.upper()} {v:.2f}" for v, n in worst.values())],
            ["LIGHT STANDARDS", f"{len(pl)} TYPE S ALUMINUM (POLES {min(q['pole_len'] for q in pl):g} TO {max(q['pole_len'] for q in pl):g} FT), 14 3/4 FT DAVIT, BREAKAWAY TRANSFORMER BASE"],
            ["LUMINAIRES", f"LED TYPE III: {lum['L100']} x 100 W, {lum['L172']} x 172 W; 2 LED UNDERDECK (27 W)"],
            ["POWER", f"2 SERVICES, 120/240 V 1 PH; 5 LIGHTING CIRCUITS AT 240 V; MAX. VOLTAGE DROP {vmax:.2f}%"],
            ["CCTV", "1 IP DOME CAMERA ON A 40 FT POLE; 12-FIBER CABLE TO THE EXISTING COUNTY PULL BOX"],
            ["CLASHES (1 FT CRITERION)", f"{len(D.clash['before'])} WITH THE CONDUIT AT 30 IN. COVER, {len(D.clash['after'])} AFTER {len(D.clash['conduit_dips'])} CONDUIT DIPS UNDER DRAINAGE PIPES"],
            ["ENGINEER'S ESTIMATE", f"${D.tot[-1][1]:,} (SHEET 03)"]]
    s.text("DESIGN SUMMARY", x, 14.35, 0.16, lv="SHT-TITLE")
    yb = s.table(x, 14.1, [3.2, 18.6], crit, 0.095, 0.27)
    notes(s, x, yb - 0.35, "OPENROADS MODEL", [
        "Terrain: model EG from NYS LiDAR points (SR917_CR45_Terrain.dgn). Geometry: 7 alignments with profiles and stationing (SR917_CR45_Geometry.dgn). Corridors: 7, from 3 templates (SR917_CR45_Corridor.dgn).",
        "Existing features (SR917_CR45_ExUtilities.dgn) and the 3D lighting and ITS model (SR917_CR45_Lighting.dgn): 290 elements, each carrying its pay items and asset data as Item Types; sheet 03 is the model's report.",
        "Plan sheets reference the 2D plan models, rotated and clipped to each sheet's named boundary; the sections on sheet 09 are drawn from the same 3D data as the model.",
    ], 0.09, 0.18, 150)


# ---------------------------------------------------------------- sheet 2
def legend(s, x, y):
    s.text("LEGEND", x, y, 0.16, lv="SHT-TITLE")
    y -= 0.5
    dx = 1.5

    def row(desc, draw, step=0.42):
        nonlocal y
        draw(x, y)
        s.text(desc, x + dx, y, 0.095)
        y -= step
    row("LIGHT STANDARD WITH DAVIT ARM AND LED LUMINAIRE, ID AND CIRCUIT (L12, CKT E4)", lambda a, b: (
        s.circle((a + 0.15, b), 0.05, "SHT-LTG"), s.line((a + 0.2, b), (a + 0.62, b), "SHT-LTG"),
        s.rect(a + 0.62, b - 0.035, a + 0.76, b + 0.035, "SHT-LTG")))
    row("LED UNDERDECK LUMINAIRE ON GIRDER BRACKET (U1, U2)", lambda a, b: (
        s.rect(a + 0.3, b - 0.03, a + 0.42, b + 0.03, "SHT-LTG-HID"), s.line((a + 0.3, b - 0.03), (a + 0.42, b + 0.03), "SHT-LTG-HID")))
    row("LIGHTING PULL BOX (670.3006)", lambda a, b: s.rect(a + 0.31, b - 0.045, a + 0.4, b + 0.045, "SHT-LTG"))
    row("LIGHTING CONDUIT IN TRENCH, 2\" RPC (670.2602, 206.03); CIRCUITS SHOWN AT THE RUN", lambda a, b: s.line((a, b), (a + 1.0, b), "SHT-LTG-COND"))
    row("TRENCHLESS CROSSING, 3\" HDPE BY DIRECTIONAL DRILLING (683.94000304)", lambda a, b: s.line((a, b), (a + 1.0, b), "SHT-LTG-BORE"))
    row("1\" GALVANIZED STEEL CONDUIT ON STRUCTURE (670.2002), JUNCTION BOX", lambda a, b: (
        s.line((a, b), (a + 1.0, b), "SHT-LTG-HID"), s.rect(a + 0.46, b - 0.02, a + 0.5, b + 0.02, "SHT-LTG-HID")))
    row("ELECTRIC SERVICE AND SERVICE CABINET ON FOUNDATION (670.40230008, 670.40240008)", lambda a, b: (
        s.rect(a + 0.28, b - 0.05, a + 0.44, b + 0.05, "SHT-LTG"), s.line((a + 0.28, b - 0.05), (a + 0.44, b + 0.05), "SHT-LTG")))
    row("CCTV CAMERA POLE (683.04104011) WITH DOME CAMERA (683.03090010)", lambda a, b: (
        s.circle((a + 0.2, b), 0.06, "SHT-ITS"), s.line((a + 0.26, b), (a + 0.34, b), "SHT-ITS"),
        s.shape([(a + 0.43, b), (a + 0.34, b + 0.04), (a + 0.34, b - 0.04)], "SHT-ITS")))
    row("FIBER CONDUIT, 2\" RPC WITH 12-FIBER CABLE (683.92201208)", lambda a, b: s.line((a, b), (a + 1.0, b), "SHT-ITS-FIB"))
    row("FIBER HANDHOLE (670.3020)", lambda a, b: s.rect(a + 0.28, b - 0.04, a + 0.4, b + 0.04, "SHT-ITS"))
    row("EXISTING DRAINAGE PIPE AND STRUCTURE (GRAY)", lambda a, b: (
        s.line((a, b - 0.025), (a + 0.8, b - 0.025), "SHT-EXIST"), s.line((a, b + 0.025), (a + 0.8, b + 0.025), "SHT-EXIST"),
        s.rect(a + 0.8, b - 0.05, a + 0.9, b + 0.05, "SHT-EXIST")))
    row("EXISTING UTILITY POLE AND OVERHEAD POWER LINE (ASSUMED)", lambda a, b: (
        s.circle((a + 0.1, b), 0.03, "SHT-EXIST"), s.line((a + 0.13, b), (a + 1.0, b), "SHT-EXIST-OH")))
    row("EXISTING UNDERGROUND POWER (ASSUMED)", lambda a, b: s.line((a, b), (a + 1.0, b), "SHT-EXIST-UG"))
    row("EXISTING GROUND CONTOURS, 2 FT (NYS LIDAR)", lambda a, b: (
        s.arc((a + 0.5, b - 0.6), 0.65, 60, 120, "SHT-EXIST-LT"), s.arc((a + 0.5, b - 0.68), 0.65, 60, 120, "SHT-EXIST-LT")))
    row("EDGE OF SHOULDER, EDGE OF TRAVELED WAY", lambda a, b: (
        s.line((a, b + 0.04), (a + 1.0, b + 0.04), "SHT-DETAIL"), s.line((a, b - 0.04), (a + 1.0, b - 0.04), "SHT-DIM")))
    row("EDGE OF PAVEMENT UNDER A BRIDGE (HIDDEN)", lambda a, b: s.line((a, b), (a + 1.0, b), "SHT-HIDDEN"))
    row("EXISTING BRIDGE DECK OUTLINE, GIRDERS BELOW", lambda a, b: (
        s.rect(a, b - 0.08, a + 1.0, b + 0.08, "SHT-DETAIL"), s.line((a, b), (a + 1.0, b), "SHT-HIDDEN")))
    row("BASELINE WITH STATION TICKS EVERY 100 FT", lambda a, b: (
        s.line((a, b), (a + 1.0, b), "SHT-CL"), s.line((a + 0.5, b - 0.08), (a + 0.5, b + 0.08), "SHT-DIM")))
    row("LIMIT OF AN ADJACENT PLAN SHEET (NAMED BOUNDARY)", lambda a, b: s.line((a, b), (a + 1.0, b), "SHT-BOUNDARY"))
    return y


def notes_sheet(s, D):
    vmax = max(c_["vd_pct"] for c_ in D.net["circuits"])
    gen = [
        "All work shall conform to the NYSDOT Standard Specifications (US Customary), Sections 206, 670, 680 and 683, the NYSDOT Highway Design Manual Chapter 12, the National Electrical Code (NFPA 70, 2023) and the standard sheets listed on sheet 11.",
        "Site: fictional route names on real terrain (NYS LiDAR). Existing drainage, the overhead power line with its underground section under the bridges, and the county fiber pull box are assumed for this exercise. The Contractor shall locate all utilities before excavation (Dig Safely New York, 811).",
        "Lighting design: IES RP-8-22 illuminance method, point by point on 5 ft grids (checked on 1 ft grids) with the luminaires' IES photometry and a light loss factor of 0.85. Partial interchange lighting: gores, ramp terminals, CR 45 between the terminals and both underpasses (warrant on sheet 01).",
        "Light standards: Type S aluminum, 29 1/2 to 36 ft, with a 14 3/4 ft single davit arm (670.15114510) on a breakaway aluminum transformer base (670.19) and an 8 ft foundation (670.0108) with the reveal not over 4 in. Pole lengths are set so the luminaires mount within 0.5 ft of 40 ft above the road; see sheet 07.",
        "Poles inside the clear zone are on breakaway bases; none is in a gore within 164 ft of the nose, in a median, on a slope steeper than 1:6 or within 10 ft of the overhead line (checks on sheet 09).",
        "Underdeck luminaires U1 and U2 mount on brackets in a girder bay, 3 ft or more inside the deck edges, with at least 14 ft 6 in. clearance above CR 45; 1 in. galvanized steel conduit runs along the bay and down the abutment to a pull box at the slope toe (sheet 10).",
        "Conduit: 2 in. rigid plastic conduit in trench with 30 in. cover (206.03, 670.2602); 3 in. HDPE by directional drilling under pavement, 4 ft deep, 5 ft past each paved edge (683.94000304). Where a run would pass within 12 in. of a drainage pipe, it dips to pass 12 in. below it (EX-P-5, EX-P-1).",
        "Pull boxes: one at each light standard, 3 ft behind it; junction pull boxes at branches, at (or within 25 ft of) each bore end and at most 300 ft apart, all 670.3006. Fiber handholes are 670.3020 (sheet 10).",
        f"Circuits: 240 V lighting circuits (camera circuit E-CAM 120 V), 2-wire plus a #6 equipment grounding conductor in every conduit; wire sizes on sheet 07; voltage drop not over 3% (worst {vmax:.2f}%). Photocell control with a lighting contactor at each service (670.60).",
        "Grounding: a ground rod at each light standard foundation and at each service, bonded with #6 copper (670.7501 in every lighting conduit).",
        "CCTV: an IP dome camera (683.03090010) on a 40 ft camera pole (683.04104011) right of Ramp A, outside the clear zones, with a field equipment cabinet on the pole (683.03010010); power from SVC-E circuit E-CAM; 12-fiber cable (683.92201208) in 2 in. conduit with handholes at most 600 ft apart to the existing county fiber pull box at CR 45 STA 34+80, spliced there (680.96050304).",
        "Quantities on sheet 03 are reported from Item Types on the 3D model elements (SR917_CR45_Lighting.dgn); they match the design ledger element by element.",
    ]
    yb = notes(s, 2.0, 20.9, "GENERAL NOTES", gen, 0.1, 0.205, 118)
    y = legend(s, 18.6, 20.9)
    ab = [("AADT", "ANNUAL AVERAGE DAILY TRAFFIC"), ("AVG", "AVERAGE"), ("AWG", "AMERICAN WIRE GAGE"), ("CCTV", "CLOSED CIRCUIT TELEVISION"),
          ("CKT", "CIRCUIT"), ("CR", "COUNTY ROAD"), ("CZ", "CLEAR ZONE"), ("EOTW", "EDGE OF TRAVELED WAY"), ("EX.", "EXISTING"),
          ("FPB", "FIBER PULL BOX"), ("FT, LF", "FEET, LINEAR FEET"), ("GALV.", "GALVANIZED"), ("HDM", "NYSDOT HIGHWAY DESIGN MANUAL"),
          ("HDPE", "HIGH-DENSITY POLYETHYLENE"), ("HH", "HANDHOLE"), ("IES", "ILLUMINATING ENGINEERING SOCIETY"), ("LED", "LIGHT-EMITTING DIODE"),
          ("LT, RT", "LEFT, RIGHT OF BASELINE"), ("MH", "MOUNTING HEIGHT"), ("NEC", "NATIONAL ELECTRICAL CODE"), ("PB", "PULL BOX"),
          ("PH, W", "PHASE, WIRE"), ("PIL", "PARTIAL INTERCHANGE LIGHTING WARRANT"), ("RLDG", "AASHTO ROADWAY LIGHTING DESIGN GUIDE"),
          ("RPC", "RIGID PLASTIC CONDUIT"), ("SR", "STATE ROUTE"), ("STA", "STATION"), ("SVC", "ELECTRIC SERVICE"), ("VD", "VOLTAGE DROP")]
    x0, y0 = 2.0, min(yb, 8.2) - 0.3
    s.text("ABBREVIATIONS", x0, y0, 0.15, lv="SHT-TITLE")
    rows_ = -(-len(ab) // 3)
    for k, (a, m) in enumerate(ab):
        cx, cy = x0 + 5.3 * (k // rows_), y0 - 0.4 - 0.21 * (k % rows_)
        s.text(a, cx, cy, 0.09)
        s.text(m, cx + 0.85, cy, 0.09)


# ---------------------------------------------------------------- sheet 3
def eoq_sheet(s, D):
    rows = [["ITEM NO.", "DESCRIPTION", "UNIT", "QUANTITY", "UNIT PRICE ($)", "AMOUNT ($)", "MODEL ELEMENTS"]]
    for r in sorted(D.est, key=lambda r: r["item"]):
        q = float(r["quantity"])
        rows.append([r["item"], r["description"][:92] + ("..." if len(r["description"]) > 92 else ""), r["unit"],
                     f"{q:,.0f}" if q.is_integer() else f"{q:,.1f}", r["unit_price"], r["amount"], str(D.elements_per_item.get(r["item"], ""))])
    s.text("ESTIMATE OF QUANTITIES AND ENGINEER'S ESTIMATE", 2.0, 21.0, 0.18, lv="SHT-TITLE")
    yb = s.table(2.0, 20.7, [1.6, 12.2, 0.8, 1.3, 1.6, 1.6, 1.6], rows, 0.1, 0.3, left=(0,), center=(2,))
    tot = [[lbl.upper(), f"{v:,}"] for lbl, v in D.tot]
    yb2 = s.table(2.0 + 20.7 - 6.4, yb - 0.25, [4.8, 1.6], tot, 0.1, 0.3, head=False)
    est_notes = json.loads((ROOT / "calcs/out/estimate_notes.json").read_text())
    notes(s, 2.0, min(yb2, yb) - 0.5, "NOTES", [
        "Quantities are read from the model: each element of SR917_CR45_Lighting.dgn carries its pay items as Item Types (library NYSDOT_PayItems), reported by the report definition \"NYSDOT\\Lighting and ITS Pay Items\". MODEL ELEMENTS is the number of elements that carry the item; their sum equals the quantity (linear items rounded up to the next 5 ft).",
        "Unit prices: NYSDOT weighted average low bids, 2023 to 2026 lettings, with outliers beyond 0.2 to 5 times the median dropped; mobilization 4% of the items, contingency 10% of items and mobilization.",
    ] + [n_.replace("  ", " ") for n_ in est_notes], 0.085, 0.17, 205)


# ---------------------------------------------------------------- sheet 7
def one_line(s, D, x, y, svc):
    sv = next(v for v in D.net["services"] if v["id"] == svc)
    cks = [c for c in D.net["circuits"] + [D.net["camera_circuit"]] if c["service"] == svc]
    s.text(f"{svc} ONE-LINE DIAGRAM (CR 45 STA {sta(sv['sta'] if 'sta' in sv else 0)})", x, y, 0.13, lv="SHT-TITLE")
    y -= 0.45
    s.circle((x + 0.25, y), 0.12, "SHT-DETAIL")
    s.text("UTILITY POLE, 120/240 V, 1 PH, 3 W (BY UTILITY)", x + 0.5, y, 0.085)
    y -= 0.3
    s.line((x + 0.25, y + 0.18), (x + 0.25, y - 0.2), "SHT-DETAIL")
    s.rect(x + 0.1, y - 0.5, x + 0.4, y - 0.2, "SHT-DETAIL")
    s.text("M", x + 0.25, y - 0.35, 0.1, "MIDDLE_CENTER")
    s.text("METER SOCKET (UTILITY APPROVED)", x + 0.5, y - 0.35, 0.085)
    y -= 0.5
    s.line((x + 0.25, y), (x + 0.25, y - 0.25), "SHT-DETAIL")
    s.arc((x + 0.25, y - 0.37), 0.12, 90, 270, "SHT-LTG")
    s.text(f"MAIN BREAKER {sv['main_breaker']}", x + 0.5, y - 0.37, 0.085)
    y -= 0.5
    s.line((x + 0.25, y), (x + 0.25, y - 0.2), "SHT-DETAIL")
    bus_y = y - 0.2
    n = len(cks)
    s.line((x + 0.25, bus_y), (x + 0.25 + 1.6 * (n - 1) + 0.01, bus_y), "SHT-BORDER")
    s.text("240 V BUS", x + 0.25 + 1.6 * (n - 1) + 0.15, bus_y, 0.08)
    for i, c in enumerate(cks):
        bx = x + 0.25 + 1.6 * i
        s.line((bx, bus_y), (bx, bus_y - 0.25), "SHT-DETAIL")
        s.arc((bx, bus_y - 0.37), 0.12, 90, 270, "SHT-LTG")
        s.text(c["breaker"], bx + 0.18, bus_y - 0.37, 0.075)
        s.line((bx, bus_y - 0.5), (bx, bus_y - 0.75), "SHT-DETAIL")
        if c["id"] != "E-CAM":
            s.line((bx - 0.1, bus_y - 0.75), (bx + 0.1, bus_y - 0.75), "SHT-LTG")
            s.line((bx - 0.1, bus_y - 0.82), (bx + 0.1, bus_y - 0.82), "SHT-LTG")
            s.text("C", bx + 0.18, bus_y - 0.785, 0.075)
        s.line((bx, bus_y - 0.82), (bx, bus_y - 1.1), "SHT-DETAIL")
        s.text(f"CKT {c['id']}", bx - 0.05, bus_y - 1.25, 0.1, lv="SHT-TITLE")
        s.text(f"{len(c['members'])} {'LUMINAIRES' if c['id'] != 'E-CAM' else 'CAMERA'}", bx - 0.05, bus_y - 1.45, 0.075)
        s.text(f"#{c['awg']} AWG", bx - 0.05, bus_y - 1.62, 0.075)
    s.text("C = CONTACTOR POLE (LIGHTING CONTACTOR, 2P, 30 A, 120 V COIL) SWITCHED BY THE PHOTOCELL (670.60)", x, bus_y - 1.95, 0.08)
    return bus_y - 2.2


def schedules_sheet(s, D):
    s.text("LIGHT STANDARD AND LUMINAIRE SCHEDULE", 2.0, 21.0, 0.16, lv="SHT-TITLE")
    rows = [["NO.", "BASELINE", "STATION", "OFFSET", "POLE (FT)", "MH (FT)", "LUMINAIRE", "CKT", "FDN TOP EL."]]
    for p in sorted(D.lay["poles"], key=lambda p: (p["kind"] != "pole", int(p["id"][1:]))):
        lw = LT.LUM[p["lum"]]
        desc = f"LED TYPE III {lw[4]:.0f} W" if p["kind"] == "pole" else f"UNDERDECK {lw[4]:.0f} W"
        rows.append([p["id"], NAMES[p["align"]], sta(p["sta"]), off(p["off"]),
                     f"{p['pole_len']:.1f}" if p["kind"] == "pole" else "-", f"{p['mh']:.1f}", desc, D.ckt.get(p["id"], ""),
                     f"{p['foundation_top']:.2f}" if p.get("foundation_top") else "-"])
    yb = s.table(2.0, 20.75, [0.55, 1.35, 1.05, 0.95, 0.85, 0.8, 1.9, 0.6, 1.1], rows, 0.085, 0.215, left=(0, 1, 6, 7), center=(0, 7))
    notes(s, 2.0, yb - 0.3, None, [
        "MH: mounting height of the luminaire above the roadway below it. Pole lengths are set in 0.5 ft steps from the model so each light standard's MH is within 0.5 ft of 40 ft.",
        "Luminaires: LED, 4000 K, Type III, 100 W (14,786 lm) and 172 W (25,836 lm); underdeck: LED, Type II, 27 W (4,500 lm). Photometry and light loss factor on sheet 02, note 3.",
    ], 0.08, 0.16, 120)
    x = 12.2
    s.text("CIRCUIT SCHEDULE AND VOLTAGE DROP", x, 21.0, 0.16, lv="SHT-TITLE")
    rows = [["CKT", "SERVICE", "BREAKER", "WIRE", "LOAD (A)", "UNITS", "FARTHEST (FT)", "VD (V)", "VD (%)", "WORST AT"]]
    for c in D.net["circuits"] + [D.net["camera_circuit"]]:
        rows.append([c["id"], c["service"], c["breaker"], f"#{c['awg']}", f"{c['amps']:.2f}", str(len(c["members"])),
                     f"{c['farthest_ft']:,}", f"{c['vd_v']:.2f}", f"{c['vd_pct']:.2f}", c["worst_at"]])
    yb = s.table(x, 20.75, [0.75, 0.85, 0.85, 0.6, 0.8, 0.6, 1.15, 0.7, 0.7, 1.2], rows, 0.085, 0.24, left=(0, 1, 2, 3, 9), center=(0, 1, 3))
    notes(s, x, yb - 0.25, None, [
        "Voltage drop: 240 V circuits (camera 120 V), copper THWN-2 at 75 C, power factor 0.95, loads at their pull boxes along the circuit; limit 3% branch circuit.",
        "Each circuit has a #6 bare copper equipment grounding conductor (670.7501).",
    ], 0.08, 0.16, 105)
    yy = one_line(s, D, x, yb - 1.1, "SVC-W")
    yy = one_line(s, D, x, yy - 0.2, "SVC-E")
    x2 = 22.6
    s.text("ILLUMINANCE RESULTS (IES RP-8-22)", x2, 21.0, 0.16, lv="SHT-TITLE")
    rows = [["ZONE", "AVG (LUX)", "TARGET", "AVG/MIN", "LIMIT", "MAX/MIN", "OK"]]
    for n_, z in D.lay["zones"].items():
        rows.append([n_.upper(), f"{z['avg_lux']:.1f}", f"{z['target_lux']:.0f}", f"{z['avg_min']:.2f}", f"{z['target_ratio']:.1f}",
                     f"{z['max_min']:.2f}", "YES" if z["pass"] else "NO"])
    yb = s.table(x2, 20.75, [3.2, 1.0, 0.8, 0.9, 0.7, 0.9, 0.5], rows, 0.085, 0.24, left=(0,), center=(6,))
    notes(s, x2, yb - 0.25, None, [
        "Point by point on 5 ft grids over each zone's pavement (rechecked on 1 ft grids), light loss factor 0.85, all luminaires on.",
        "Underpass zones include the shading of the bridge decks on the pole-mounted luminaires.",
    ], 0.08, 0.16, 85)


# ---------------------------------------------------------------- sheet 8
def service_sheet(s, D):
    # service cabinet elevation (schematic)
    x, y = 2.5, 12.6
    s.text("SERVICE CABINET ELEVATION (TYPICAL, SVC-W AND SVC-E)", 2.0, 21.0, 0.15, lv="SHT-TITLE")
    s.text("NOT TO SCALE", 2.0, 20.75, 0.09)
    g = y
    s.line((x - 0.5, g), (x + 6.5, g), "SHT-GROUND")
    s.rect(x + 1.0, g - 0.9, x + 4.0, g + 0.35, "SHT-DETAIL")          # foundation
    s.rect(x + 1.4, g + 0.35, x + 3.6, g + 4.6, "SHT-DETAIL")          # cabinet
    s.rect(x + 1.7, g + 3.0, x + 2.4, g + 4.2, "SHT-DETAIL")           # meter
    s.circle((x + 2.05, g + 3.6), 0.25, "SHT-DETAIL")
    s.rect(x + 2.6, g + 1.0, x + 3.4, g + 4.2, "SHT-DETAIL")           # panel
    s.line((x + 2.5, g + 4.6), (x + 2.5, g + 5.4), "SHT-DETAIL")       # photocell mast
    s.circle((x + 2.5, g + 5.55), 0.15, "SHT-LTG")
    for k in range(3):
        cx = x + 1.7 + k * 0.7
        s.lstr([(cx, g + 0.35), (cx, g - 0.6), (cx + 0.25, g - 0.8), (cx + 0.9, g - 0.8)], "SHT-LTG")
    for rx in (x + 4.5, x + 5.1):
        s.line((rx, g + 0.1), (rx, g - 1.6), "SHT-DETAIL")
    s.lstr([(x + 3.4, g + 0.5), (x + 3.8, g + 0.5), (x + 3.8, g + 0.1), (x + 5.1, g + 0.1)], "SHT-DETAIL")
    for t, (lx, ly), (tx, ty) in [
        ("PHOTOELECTRIC CONTROL, NORTH FACING (670.60)", (x + 2.65, g + 5.6), (x + 3.2, g + 6.0)),
        ("METER SOCKET (UTILITY APPROVED)", (x + 1.7, g + 3.6), (x - 0.4, g + 4.9)),
        ("SERVICE CABINET, NEMA 3R, LOCKABLE (670.40230008): MAIN BREAKER, BRANCH BREAKERS, LIGHTING CONTACTOR", (x + 3.6, g + 2.8), (x + 4.0, g + 3.4)),
        ("CONCRETE FOUNDATION (670.40240008), TOP 4 IN. ABOVE GRADE", (x + 4.0, g - 0.3), (x + 4.3, g + 0.9)),
        ("2 IN. CONDUIT SWEEPS TO THE CIRCUITS AND THE UTILITY", (x + 2.9, g - 0.8), (x + 2.6, g - 2.3)),
        ("2 GROUND RODS, 5/8 IN. x 8 FT, 6 FT APART; #6 CU GROUNDING ELECTRODE CONDUCTOR", (x + 5.1, g - 1.0), (x + 5.6, g - 0.6)),
    ]:
        s.line((lx, ly), (tx, ty), "SHT-LEADER")
        s.text(t, tx + 0.05, ty, 0.085)
    rows = [["SERVICE", "LOCATION", "LUMINAIRES", "LIGHTING (W)", "TOTAL (VA)", "AMPS AT 240 V", "MAIN", "BRANCH CIRCUITS"]]
    for sv in D.net["services"]:
        rows.append([sv["id"], f"CR 45 STA {sta(sv['sta'])}, {off(sv['off'])}", str(sv["luminaires"]), f"{sv['lighting_w']:,.0f}",
                     f"{sv['total_va']:,}", f"{sv['amps_240']:.2f}", sv["main_breaker"], ", ".join(sv["branch_circuits"])])
    s.text("SERVICE LOADS", 2.0, 5.9, 0.15, lv="SHT-TITLE")
    yb = s.table(2.0, 5.65, [0.9, 2.6, 1.0, 1.1, 1.0, 1.2, 0.9, 1.9], rows, 0.085, 0.26, left=(0, 1, 6, 7))
    notes(s, 2.0, yb - 0.25, None, [
        "Each service: utility drop from the existing pole beside it (CR 45 overhead line), meter, 2P 60 A main, lighting contactor switched by the photocell, 2P 20 A branch breakers for the 240 V lighting circuits, 1P 20 A for the camera (SVC-E).",
        "Panel and contactor are rated for the available fault current the utility gives; label per NEC 110.24.",
    ], 0.08, 0.16, 120)
    # conduit and cable schedule
    x = 15.6
    s.text("CONDUIT AND CABLE SCHEDULE", x, 21.0, 0.16, lv="SHT-TITLE")
    rows = [["FROM", "TO", "LENGTH (FT)", "TRENCH", "BORE", "CIRCUITS", "CONDUCTORS", "FILL %"]]
    for r in sorted(D.net["runs"], key=lambda r: (r["circuits"][0] if r["circuits"] else "~", r["from"])):
        rows.append([r["from"], r["to"], f"{r['length_ft']:.0f}", f"{r['trench_ft']:.0f}", f"{r['bore_ft']:.0f}" if r["bore_ft"] else "-",
                     ", ".join(r["circuits"]), " + ".join(r["conductors"]), f"{r['fill_pct']:.1f}"])
    yb = s.table(x, 20.75, [1.2, 1.2, 1.05, 0.85, 0.7, 1.4, 2.75, 0.8], rows, 0.08, 0.19, left=(0, 1, 5, 6), center=(4,))
    notes(s, x, yb - 0.25, None, [
        "Conduit: 2 in. RPC in trench, 30 in. cover; at bores, 3 in. HDPE (lengths under BORE). Conductors: single conductor copper, sizes per circuit (sheet 07), plus a #6 bare equipment grounding conductor.",
        "Fill: conductor area over conduit area; the limit is 40% for three or more conductors (NEC Chapter 9, Table 1).",
    ], 0.08, 0.16, 120)


# ---------------------------------------------------------------- sheet 9
SECTION_POLES = ["L5", "L15", "L13", "L9", "L30"]


def section(s, D, p, ox, oy, cw, chh, sc=10.0):
    """Section across the pole's baseline through the pole (looking up station), 1 in. = 10 ft."""
    a = D.A[p["align"]]
    lo, hi = a.sec["shoulders"]
    llo, lhi = a.sec["lanes"]
    t_lum = a.station_offset(p["lum_x"], p["lum_y"])[1]
    tmin, tmax = min(lo, p["off"], t_lum) - 10, max(hi, p["off"], t_lum) + 10
    zmin = p["foundation_top"] - 8.0 - 3.0
    zmax = p["lum_z"] + 5.0
    x0 = ox + (cw - (tmax - tmin) / sc) / 2
    y0 = oy + 0.7
    P = lambda t, z: (x0 + (t - tmin) / sc, y0 + (z - zmin) / sc)
    ts = np.arange(tmin, tmax + 0.01, 1.0)
    gnd = [P(t, M.ground(*a.xy(p["sta"], t))) for t in ts]
    s.lstr(gnd, "SHT-GROUND")
    rd = [P(t, a.z_at(p["sta"], t)) for t in np.arange(lo, hi + 0.01, 1.0)]
    s.lstr(rd, "SHT-DETAIL")
    s.line(P(0, zmin + 1), P(0, zmax - 1), "SHT-CL")
    s.text(f"{NAMES[p['align']]} BASELINE", *P(0, zmax - 0.5), 0.07, "MIDDLE_CENTER")
    pz = p["foundation_top"]
    s.rect(*P(p["off"] - 1, pz - 8.0), *P(p["off"] + 1, pz), "SHT-DETAIL")
    s.rect(*P(p["off"] - 0.7, pz), *P(p["off"] + 0.7, p["shaft_base"]), "SHT-DETAIL")
    top = p["shaft_base"] + p["pole_len"]
    s.shape([P(p["off"] - 0.33, p["shaft_base"]), P(p["off"] + 0.33, p["shaft_base"]), P(p["off"] + 0.19, top), P(p["off"] - 0.19, top)], "SHT-LTG")
    sg = 1 if t_lum > p["off"] else -1
    R = LT.ARM_RISE
    arcpts = [P(p["off"] + sg * (R - R * math.cos(th)), top + R * math.sin(th)) for th in np.linspace(0, math.pi / 2, 10)]
    s.lstr(arcpts + [P(t_lum - sg * 1.2, top + R)], "SHT-LTG")
    s.rect(*P(t_lum - 1.25, p["lum_z"] - 0.3), *P(t_lum + 1.25, p["lum_z"] + 0.2), "SHT-LTG")
    z_rd = a.z_at(p["sta"], max(lo, min(hi, t_lum)))
    s.line(P(t_lum, z_rd), P(t_lum, p["lum_z"] - 0.4), "SHT-DIM")
    side = 1 if t_lum >= 0 else -1          # MH label on the side of its dimension line away from the baseline
    s.text(f"MH {p['mh']:.1f}'", *P(t_lum + side * 0.6, (z_rd + p["lum_z"]) / 2), 0.08, "MIDDLE_LEFT" if side > 0 else "MIDDLE_RIGHT")
    edge = lhi if p["off"] > 0 else llo
    dz = min(a.z_at(p["sta"], edge), M.ground(*a.xy(p["sta"], p["off"]))) - 4.0
    s.line(P(edge, dz), P(p["off"], dz), "SHT-DIM")
    for t in (edge, p["off"]):
        s.line(P(t, dz - 0.7), P(t, dz + 0.7), "SHT-DIM")
    ck = D.lay["checks"][p["id"]]
    pr = 1 if p["off"] > edge else -1       # dimension text ends short of the foundation, toward the road
    s.text(f"{abs(p['off'] - edge):.1f}' EOTW TO POLE", *P(p["off"] - pr * 1.6, dz - 1.6), 0.08, "MIDDLE_RIGHT" if pr > 0 else "MIDDLE_LEFT")
    s.text(f"{p['id']}: {NAMES[p['align']]} STA {sta(p['sta'])}, {off(p['off'])}", ox + 0.1, oy + chh - 0.25, 0.11, lv="SHT-TITLE")
    s.text(f"POLE {p['pole_len']:.1f} FT; REVEAL {ck['R3 reveal <= 4 in.'][1]} IN.; SLOPE AT POLE {ck['R2 approach slope 1:6 or flatter'][1]}",
           ox + 0.1, oy + chh - 0.5, 0.08)
    s.text(f"CLEAR ZONE: {ck['clear zone'][1].upper()}", ox + 0.1, oy + chh - 0.7, 0.08)
    for zz in range(int(math.ceil(zmin / 5) * 5), int(zmax), 5):
        q = P(tmin, zz)
        s.line((q[0] - 0.08, q[1]), (q[0], q[1]), "SHT-DIM")
        if zz % 10 == 0:
            s.text(f"{zz}", q[0] - 0.12, q[1], 0.065, "MIDDLE_RIGHT")
    tg = tmin + 0.5 if p["off"] > 0 else tmax - 0.5      # ground label at the end away from the pole
    s.text("EXISTING GROUND (LIDAR)", *P(tg, M.ground(*a.xy(p["sta"], tg)) - 1.5), 0.08, "MIDDLE_LEFT" if p["off"] > 0 else "MIDDLE_RIGHT")


def sections_sheet(s, D):
    cw, chh = 7.4, 8.6
    cells = [(1.8 + i * cw, 12.4 - j * chh) for j in range(2) for i in range(3)]
    for k, (pid, (ox, oy)) in enumerate(zip(SECTION_POLES, cells)):
        section(s, D, D.poles[pid], ox, oy, cw, chh)
    ox, oy = cells[5]
    u = D.poles["U1"]
    a = D.A["CR45"]
    s.text(f"U1: CR 45 STA {sta(u['sta'])}, {off(u['off'])} (UNDER THE SR 917 SB BRIDGE)", ox + 0.1, oy + chh - 0.25, 0.11, lv="SHT-TITLE")
    s.text(f"VERTICAL CLEARANCE TO THE LUMINAIRE {u['clearance']:.1f} FT (14 FT 6 IN. MIN.); 3 FT OR MORE INSIDE THE DECK EDGES", ox + 0.1, oy + chh - 0.5, 0.08)
    sc = 10.0
    tmin, tmax = -26, 26
    zmin, zmax = u["ground"] - 3, u["soffit"] + 9
    x0, y0 = ox + (cw - (tmax - tmin) / sc) / 2, oy + 0.9
    P = lambda t, z: (x0 + (t - tmin) / sc, y0 + (z - zmin) / sc)
    s.lstr([P(t, M.ground(*a.xy(u["sta"], t))) for t in np.arange(tmin, tmax + 0.1, 1.0)], "SHT-GROUND")
    s.lstr([P(t, a.z_at(u["sta"], t)) for t in np.arange(-16, 16.1, 1.0)], "SHT-DETAIL")
    s.rect(*P(tmin + 2, u["soffit"] + LT.DECK_DEPTH - 0.75), *P(tmax - 2, u["soffit"] + LT.DECK_DEPTH), "SHT-DETAIL")
    for gx in np.arange(tmin + 5, tmax - 2, 8.0):
        s.rect(*P(gx - 0.75, u["soffit"]), *P(gx + 0.75, u["soffit"] + LT.DECK_DEPTH - 0.75), "SHT-DETAIL")
    t = u["off"]
    s.rect(*P(t - 0.75, u["lum_z"] - 0.25), *P(t + 0.75, u["lum_z"] + 0.25), "SHT-LTG")
    s.line(P(t, u["lum_z"] + 0.25), P(t, u["soffit"]), "SHT-LTG")
    s.line(P(t, a.z_at(u["sta"], t)), P(t, u["lum_z"] - 0.3), "SHT-DIM")
    s.text(f"{u['clearance']:.1f}'", *P(t + 0.6, (a.z_at(u['sta'], t) + u["lum_z"]) / 2), 0.08)
    s.text("GIRDERS AND DECK (SECTION SCHEMATIC, LOOKING ALONG CR 45)", *P(0, u["soffit"] + LT.DECK_DEPTH + 1.5), 0.07, "MIDDLE_CENTER")
    s.text("CR 45", *P(0, a.z_at(u["sta"], 0) - 1.3), 0.08, "MIDDLE_CENTER")
    # pole placement check table
    x = 24.3
    s.text("POLE PLACEMENT CHECKS (LIDAR GROUND AND FINISHED GRADE)", x, 21.0, 0.14, lv="SHT-TITLE")
    rows = [["POLE", "SLOPE", "REVEAL (IN.)", "TO OH LINE (FT)", "CLEAR ZONE / EOTW TO POLE"]]
    for pid in sorted((k for k in D.lay["checks"] if k.startswith("L")), key=lambda k: int(k[1:])):
        ck = D.lay["checks"][pid]
        cz = ck["clear zone"][1]
        m = re.match(r"([\d.]+) ft from (.+?) lane edge; CZ (\d+) ft; (\w+)", cz)
        czs = f"{m.group(1)} FT FROM {m.group(2).upper()}; CZ {m.group(3)}; {m.group(4).upper()}" if m else cz.upper()
        rows.append([pid, ck["R2 approach slope 1:6 or flatter"][1], str(ck["R3 reveal <= 4 in."][1]), f"{float(ck['R6 overhead line >= 10 ft'][1]):.0f}", czs])
    yb = s.table(x, 20.75, [0.5, 0.65, 0.85, 1.1, 5.95], rows, 0.07, 0.205, left=(0, 1, 4), center=(0, 1, 2))
    notes(s, x, yb - 0.2, None, [
        "Every light standard passes: not in an exit gore within 164 ft of the nose, approach slope 1:6 or flatter, reveal 4 in. or less, not in a median, clear of pavement, 10 ft or more from the overhead line, 10 ft or more from the decks. Inside the clear zone the base is breakaway.",
    ], 0.07, 0.14, 95)


# ---------------------------------------------------------------- sheet 10
def details_sheet(s, D):
    # trench
    x, y = 2.0, 20.9
    s.text("CONDUIT TRENCH", x, y, 0.13, lv="SHT-TITLE")
    s.text('SCALE 1" = 1\'', x, y - 0.22, 0.08)
    g = y - 1.0
    s.line((x, g), (x + 4.4, g), "SHT-DETAIL")
    s.lstr([(x + 1.6, g), (x + 1.6, g - 3.4), (x + 2.6, g - 3.4), (x + 2.6, g)], "SHT-DETAIL")
    for k in range(2):
        s.circle((x + 1.9 + k * 0.4, g - 2.5 - 0.1), 0.1, "SHT-LTG")
    s.line((x + 1.65, g - 1.0), (x + 2.55, g - 1.0), "SHT-HIDDEN")
    for t, (lx, ly), (tx, ty) in [("WARNING TAPE 12 IN. BELOW GRADE", (x + 2.5, g - 1.0), (x + 2.9, g - 0.5)),
                                  ("2 IN. RPC, 30 IN. MIN. COVER", (x + 2.3, g - 2.6), (x + 2.9, g - 2.2)),
                                  ("SELECT BACKFILL, RESTORE SURFACE (206.03)", (x + 2.2, g - 1.8), (x + 2.9, g - 1.45))]:
        s.line((lx, ly), (tx, ty), "SHT-LEADER")
        s.text(t, tx + 0.05, ty, 0.075)
    s.line((x + 1.2, g), (x + 1.2, g - 2.5), "SHT-DIM")
    s.text("30\"", x + 1.15, g - 1.25, 0.08, "MIDDLE_RIGHT")
    # bore
    x = 8.2
    s.text("TRENCHLESS CROSSING", x, y, 0.13, lv="SHT-TITLE")
    s.text('NOT TO SCALE', x, y - 0.22, 0.08)
    g = y - 1.2
    s.line((x, g), (x + 6.0, g), "SHT-DETAIL")
    s.rect(x + 1.2, g - 0.12, x + 4.8, g, "SHT-DETAIL")
    s.text("PAVEMENT", x + 3.0, g + 0.15, 0.08, "MIDDLE_CENTER")
    s.lstr([(x + 0.4, g - 0.5), (x + 0.8, g - 1.4), (x + 5.2, g - 1.4), (x + 5.6, g - 0.5)], "SHT-LTG-BORE")
    for px in (x + 0.2, x + 5.4):
        s.rect(px, g - 0.6, px + 0.4, g, "SHT-LTG")
    s.line((x + 3.0, g - 0.12), (x + 3.0, g - 1.4), "SHT-DIM")
    s.text("4 FT MIN.", x + 3.1, g - 0.8, 0.075)
    s.line((x + 4.8, g - 1.75), (x + 5.4, g - 1.75), "SHT-DIM")
    s.text("5 FT MIN. PAST THE PAVED EDGE", x + 5.1, g - 1.95, 0.075, "MIDDLE_CENTER")
    s.text("3 IN. HDPE BY DIRECTIONAL DRILLING (683.94000304); LIGHTING PULL BOX AT (OR WITHIN 25 FT OF) EACH END", x, g - 2.35, 0.08)
    # pull box
    x = 15.2
    s.text("LIGHTING PULL BOX", x, y, 0.13, lv="SHT-TITLE")
    s.text("NOT TO SCALE", x, y - 0.22, 0.08)
    g = y - 1.0
    s.line((x, g), (x + 4.2, g), "SHT-DETAIL")
    s.rect(x + 1.0, g - 2.0, x + 3.0, g + 0.05, "SHT-DETAIL")
    s.rect(x + 0.9, g - 2.6, x + 3.1, g - 2.0, "SHT-HIDDEN")
    s.lstr([(x + 0.2, g - 1.6), (x + 1.0, g - 1.6)], "SHT-LTG")
    s.lstr([(x + 3.0, g - 1.6), (x + 3.8, g - 1.6)], "SHT-LTG")
    s.text("COVER: \"LIGHTING\", BOLTED", x + 2.0, g + 0.25, 0.075, "MIDDLE_CENTER")
    s.text("12 IN. CRUSHED STONE DRAIN", x + 2.0, g - 2.85, 0.075, "MIDDLE_CENTER")
    s.text("670.3006: 5 TO 7.5 CF (FIBER HANDHOLES: 670.3020, 10.1 TO 15 CF)", x, g - 3.2, 0.08)
    s.text("PER STANDARD SHEET 680-02; 3 FT BEHIND EACH POLE", x, g - 3.4, 0.08)
    # camera pole
    x = 20.4
    cid, cal, csta, coff = N.CAMERA
    s.text("CCTV CAMERA POLE", x, y, 0.13, lv="SHT-TITLE")
    s.text("NOT TO SCALE", x, y - 0.22, 0.08)
    g = y - 6.4
    s.line((x, g), (x + 4.5, g), "SHT-DETAIL")
    s.rect(x + 1.55, g - 1.6, x + 2.15, g + 0.05, "SHT-DETAIL")
    s.shape([(x + 1.7, g + 0.05), (x + 2.0, g + 0.05), (x + 1.93, g + 5.0), (x + 1.77, g + 5.0)], "SHT-ITS")
    s.line((x + 1.93, g + 4.85), (x + 2.6, g + 4.85), "SHT-ITS")
    s.arc((x + 2.6, g + 4.75), 0.12, 180, 360, "SHT-ITS")
    s.rect(x + 2.0, g + 0.5, x + 2.4, g + 1.25, "SHT-ITS")
    rf, df = C.FOUND_CAM
    for t, (lx, ly), (tx, ty) in [("IP DOME CAMERA (683.03090010)", (x + 2.7, g + 4.7), (x + 3.0, g + 5.2)),
                                  (f"{Q.CAMERA_POLE_FT:.0f} FT CAMERA POLE (683.04104011)", (x + 1.95, g + 3.0), (x + 2.6, g + 3.4)),
                                  ("FIELD EQUIPMENT CABINET", (x + 2.4, g + 0.9), (x + 2.8, g + 1.5)),
                                  (f"FOUNDATION {2 * rf:.0f} FT DIA. x {df:.0f} FT", (x + 2.15, g - 0.8), (x + 2.6, g - 0.5))]:
        s.line((lx, ly), (tx, ty), "SHT-LEADER")
        s.text(t, tx + 0.05, ty, 0.08)
    s.text("(683.03010010)", x + 2.85, g + 1.3, 0.08)
    s.text(f"{cid}: {NAMES[cal]} STA {sta(csta)}, {off(coff)}", x, g - 1.95, 0.08)
    s.text("POWER: SVC-E CIRCUIT E-CAM", x, g - 2.15, 0.08)
    # underdeck
    x = 26.0
    s.text("UNDERDECK LUMINAIRE MOUNTING", x, y, 0.13, lv="SHT-TITLE")
    s.text("NOT TO SCALE", x, y - 0.22, 0.08)
    g = y - 1.0
    s.rect(x, g - 0.4, x + 4.4, g, "SHT-DETAIL")
    for gx in (x + 0.4, x + 1.95, x + 3.5):
        s.rect(gx, g - 2.2, gx + 0.45, g - 0.4, "SHT-DETAIL")
    s.circle((x + 2.95, g - 0.55), 0.07, "SHT-LTG")                     # conduit in the bay
    s.rect(x + 2.8, g - 1.05, x + 3.1, g - 0.75, "SHT-LTG")             # junction box
    s.line((x + 2.95, g - 1.05), (x + 2.95, g - 1.65), "SHT-LTG")       # lead to the luminaire
    s.rect(x + 2.55, g - 1.95, x + 3.2, g - 1.65, "SHT-LTG")            # luminaire
    s.lstr([(x + 3.2, g - 1.8), (x + 3.5, g - 1.8)], "SHT-DETAIL")      # bracket to the girder web
    for t, (lx, ly), (tx, ty) in [("1 IN. GALV. STEEL CONDUIT (670.2002)", (x + 3.02, g - 0.55), (x + 4.6, g - 0.3)),
                                  ("NEMA 4 JUNCTION BOX (670.41090611)", (x + 3.1, g - 0.9), (x + 4.6, g - 0.85)),
                                  ("BRACKET TO THE GIRDER WEB", (x + 3.4, g - 1.8), (x + 4.6, g - 1.4)),
                                  ("LED UNDERDECK LUMINAIRE", (x + 3.0, g - 1.95), (x + 4.6, g - 2.4))]:
        s.line((lx, ly), (tx, ty), "SHT-LEADER")
        s.text(t, tx + 0.05, ty, 0.08)
    s.text("(670.00910011)", x + 4.65, g - 2.58, 0.08)
    s.text("CONDUIT RUNS ALONG THE BAY AND DOWN THE ABUTMENT", x, g - 3.0, 0.08)
    s.text("TO A PULL BOX AT THE SLOPE TOE (PB-UNB, PB-USB).", x, g - 3.2, 0.08)
    s.text("LUMINAIRE 3 FT OR MORE INSIDE THE DECK EDGES.", x, g - 3.4, 0.08)
    # fiber strip plan
    st = D.plan["strip"]
    sw, sh = st["size"][0] / PJ.SCALE, st["size"][1] / PJ.SCALE
    at = (2.0 + sw / 2, 9.4)
    a = D.A["CR45"]
    s.text(f"FIBER CONDUIT PLAN, CR 45 STA {sta(st['s0'])} TO {sta(st['s1'])}", 2.0, at[1] + sh / 2 + 0.95, 0.14, lv="SHT-TITLE")
    s.text('SCALE 1" = 50\'  (CONTINUES FROM SHEET 05)', 2.0, at[1] + sh / 2 + 0.7, 0.09)
    for model in ("Existing Contours", "Lighting Plan"):
        s.ref(model, PJ.SCALE, at, st["center"], st["rot"], (sw - 0.04, sh - 0.04))
    s.rect(at[0] - sw / 2, at[1] - sh / 2, at[0] + sw / 2, at[1] + sh / 2, "SHT-TABLE")
    f = xf(st["center"], st["rot"], at, PJ.SCALE)
    frame = sbox(at[0] - sw / 2, at[1] - sh / 2, at[0] + sw / 2, at[1] + sh / 2)
    L = Labeler(s, sbox(at[0] - sw / 2 + 0.04, at[1] - sh / 2 - 1.0, at[0] + sw / 2 - 0.04, at[1] + sh / 2 + 0.45),
                plan_obstacles(D, f, frame))
    in_frame = lambda q, m=0.1: frame.buffer(-m).contains(Point(q))
    fib = D.net["fiber"]
    route = LineString(fib["xy"])
    hh_at = [route.project(Point(h_)) for h_ in fib["handholes"]]
    for k, h_ in enumerate(fib["handholes"], 1):
        q = f(*h_)
        if in_frame(q):
            L.put(q, [f"HH-{k} FIBER HANDHOLE", f"CR 45 STA {sta(a.station_offset(*h_)[0])}, {off(a.station_offset(*h_)[1])}"], [0.08, 0.08], r0=0.06)
    fpb = next(e for e in D.plan["existing"] if e["kind"] == "fiber_pb")
    fs, fo = a.station_offset(fpb["x"], fpb["y"])
    q = f(fpb["x"], fpb["y"])
    L.put(q, ["EX-FPB EXISTING COUNTY FIBER PULL BOX (ASSUMED)", f"CR 45 STA {sta(fs)}, {off(fo)}: SPLICE (680.96050304)"], [0.08, 0.08], r0=0.06)
    q = f(*a.xy(3000, -14))
    L.put(q, ["CR 45"], [0.12], r0=0.0, dists=(0.0, 0.1, 0.2))
    q = f(*a.xy(2850, 28))
    L.put(q, ["FIBER CONDUIT, 28 FT RT OF THE CR 45 BASELINE"], [0.08], r0=0.02)
    station_labels(L, D, f, lambda q, m=0.3: in_frame(q, m), only=("CR45",))
    s.north(at[0] + sw / 2 + 1.0, at[1], 90.0 - st["rot"], 0.35)
    ra = D.A["RAMP_A"]
    ra_off = [ra.station_offset(*q_)[1] for q_ in fib["xy"][:40]]
    cr_pts = [a.station_offset(*q_) for q_ in fib["xy"] if abs(a.station_offset(*q_)[1] - 28.0) < 0.05]
    cable = fib["length_ft"] + 2 * 30.0 + 50.0 * len(fib["handholes"])
    seg = [hh_at[0]] + [hh_at[i] - hh_at[i - 1] for i in range(1, len(hh_at))] + [route.length - hh_at[-1]]
    notes(s, 2.0, at[1] - sh / 2 - 1.0, "NOTES - CCTV AND FIBER", [
        f"Fiber route: from {cid} ({NAMES[cal]} STA {sta(csta)}, sheet 04) along Ramp A, {np.median(ra_off):.0f} ft right of its baseline, "
        f"to CR 45 at STA {sta(min(c_[0] for c_ in cr_pts))} (sheet 05), then {28:.0f} ft right of the CR 45 baseline to EX-FPB at STA {sta(fs)}. "
        f"Conduit {fib['length_ft']:,.0f} ft; cable {math.ceil(cable / 5) * 5:,.0f} LF including slack (683.92201208).",
        f"Handholes HH-1 at the turn onto CR 45 and HH-2; pulls of {', '.join(f'{v:,.0f}' for v in seg)} ft, each 600 ft or less. "
        "Slack: a 50 ft coil in each handhole and 30 ft at each end.",
        "The camera cabinet holds the field switch, media converter, surge protection and the camera power supply, fed from SVC-E circuit E-CAM (1P 20 A, 120 V).",
    ], 0.085, 0.17, 150)


# ---------------------------------------------------------------- sheet 11
def standards_sheet(s, D):
    rows = [["STANDARD SHEET (NYSDOT, US CUSTOMARY)", "USED FOR"],
            ["670-01 Lamppost foundations", "Light standard foundations, 8 ft (670.0108), 33 locations"],
            ["670-02 Light standard details", "Type S light standards and breakaway transformer bases (670.15114510, 670.19)"],
            ["670-03 Davit arm, wood pole bracket arm and deep foundations", "14 3/4 ft single davit arms on the Type S standards"],
            ["680-02 Precast standard rectangular pullboxes, frames and covers", "Lighting pull boxes (670.3006) and fiber handholes (670.3020)"],
            ["680-04 Pullbox, conduit and ground rod installation details", "Conduit in trench (670.2602, 206.03), ground rods and #6 ground wire (670.7501)"],
            ["680-05 Base- and pole-mounted cabinet installation details", "Service cabinets on foundations (670.40230008, 670.40240008)"]]
    s.text("NYSDOT STANDARD SHEETS REFERENCED", 2.0, 20.9, 0.16, lv="SHT-TITLE")
    y = s.table(2.0, 20.6, [6.6, 8.6], rows, 0.1, 0.32)
    s.text("Sheet numbers and titles: NYSDOT US Customary standard sheets in effect 05/01/24. Use the sheets in effect on the letting date.", 2.0, y - 0.35, 0.1)
    rows = [["SPECIAL DETAIL", "SHEET"],
            ["Underdeck luminaire mounting, conduit on structure", "10"],
            ["CCTV camera pole, field cabinet and fiber route", "10"],
            ["Trenchless crossing (directional drilling)", "10"],
            ["Service cabinet elevation and service loads", "08"],
            ["One-line diagrams, circuit schedule", "07"],
            ["Pole placement sections (LiDAR ground and finished grade)", "09"]]
    s.text("SPECIAL DETAILS IN THIS SET", 2.0, y - 1.0, 0.16, lv="SHT-TITLE")
    y2 = s.table(2.0, y - 1.3, [8.0, 1.2], rows, 0.1, 0.3, center=(1,))
    rows = [["FILE", "CONTENTS"],
            ["SR917_CR45_Terrain.dgn", "Terrain model EG from NYS LiDAR points (72,316 points, 141,373 triangles)"],
            ["SR917_CR45_Geometry.dgn", "7 alignments with profiles: SR 917 NB and SB, Ramps A to D, CR 45"],
            ["SR917_CR45_Corridor.dgn", "7 corridors from 3 templates (mainline, ramp, county road)"],
            ["SR917_CR45_ExUtilities.dgn", "Existing drainage, overhead line and underground section, bridge decks, county fiber pull box"],
            ["SR917_CR45_Lighting.dgn", "3D lighting and ITS model, 290 elements with pay item and asset Item Types; 2D plan and contour models; named boundaries"],
            ["SR917_CR45_Sheets.dgn", "These 11 sheet models"],
            ["LandXML (build/landxml)", "Alignments, profiles and the terrain surface for exchange"]]
    s.text("MODEL FILES (OPENROADS DESIGNER 2026, NAD83 NEW YORK WEST, US SURVEY FT, EPSG 2262)", 17.8, 20.9, 0.14, lv="SHT-TITLE")
    s.table(17.8, 20.6, [3.6, 12.0], rows, 0.09, 0.3)
    notes(s, 17.8, 17.6, "SPECIAL NOTES", [
        "Breakaway transformer bases shall be listed as meeting the AASHTO Manual for Assessing Safety Hardware (MASH) for the pole, arm and luminaire furnished.",
        "Luminaires: LED, 4000 K, Type III, NEMA 7-pin photocell receptacle shorted (control at the service), 10 kV surge protection; submit IES files matching the design photometry (100 W, 14,786 lm; 172 W, 25,836 lm) or the Contractor's own with a point-by-point check to the criteria on sheet 01.",
        "Underdeck luminaires: vandal-resistant, wet-location listed; mount to the girder web with stainless hardware; no drilling of the girder flanges.",
        "CCTV: camera with pan, tilt and zoom, heater and blower, PoE or 120 V; configure and integrate with the owner's video system.",
        "Fiber: 12-fiber single-mode loose tube cable, fusion splice at EX-FPB, test each fiber (OTDR both directions) and submit the results.",
    ], 0.09, 0.18, 120)


def build():
    D = Data()
    sheets = [Sheet(i) for i in range(1, len(TITLES) + 1)]
    for s in sheets:
        s.frame()
    title_sheet(sheets[0], D)
    notes_sheet(sheets[1], D)
    eoq_sheet(sheets[2], D)
    wins = D.plan["windows"]
    missed = {}
    for s, w in zip(sheets[3:6], wins):
        L = plan_sheet(s, D, w, [o for o in wins + [D.plan["strip"]] if o is not w])
        missed[s.n] = L.missed
    schedules_sheet(sheets[6], D)
    service_sheet(sheets[7], D)
    sections_sheet(sheets[8], D)
    details_sheet(sheets[9], D)
    standards_sheet(sheets[10], D)
    out = {"levels": LEVELS, "linestyles": PJ.LINESTYLES, "plan_file": f"{DGN}\\{PLAN_FILE}", "sheets": [
        {"n": s.n, "name": f"{s.n:02d} {sheet_title(TITLES[s.n - 1])}", "elements": s.el, "refs": s.refs} for s in sheets]}
    (OUT / "sheets.json").write_text(json.dumps(out))
    print({s.n: (len(s.el), len(s.refs)) for s in sheets})
    print("labels placed at a fallback spot:", {k: v for k, v in missed.items() if v})


if __name__ == "__main__":
    build()
