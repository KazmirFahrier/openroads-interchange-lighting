"""Mac-side preview of json/sheets.json (with the plan references drawn from json/plan.json): one PNG per sheet,
for checking layouts before building them in OpenRoads. usage: preview_sheets.py <out dir> [dpi] [sheet numbers]"""
import json
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Arc, Circle, Polygon as MPoly, Rectangle  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
J = ROOT / "ord" / "json"
COL = {0: "black", 1: "blue", 3: "red", 5: "#8000a0", 6: "#e07000", 8: "#808080", 9: "#c0c0c0"}
STY = {0: "-", 1: ":", 2: (0, (4, 3)), 3: (0, (8, 4)), 4: (0, (8, 3, 1, 3)), 5: (0, (2, 2)), 7: (0, (10, 3, 3, 3))}
CUSTOM = (0, (6, 2, 1.5, 2))


def style(levels, lv, scale=1.0):
    c, w, st, _ = levels[lv]
    ls = STY.get(st, "-") if not isinstance(st, str) else CUSTOM
    return COL.get(c, "black"), 0.35 + 0.45 * w, ls


def draw(ax, e, levels, T=None, clip=None):
    T = T or (lambda x, y: (x, y))
    col, lw, ls = style(levels, e["lv"])
    arts = []
    if e["t"] in ("line", "lstr", "shape"):
        p = [T(*q) for q in e["p"]] + ([T(*e["p"][0])] if e["t"] == "shape" else [])
        arts += ax.plot([q[0] for q in p], [q[1] for q in p], color=col, lw=lw, ls=ls)
    elif e["t"] == "circle":
        c = T(*e["c"])
        r = e["r"] * (T(1, 0)[0] - T(0, 0)[0] if False else 1.0)
        arts.append(ax.add_patch(Circle(c, e.get("_r", e["r"]), fill=False, color=col, lw=lw)))
    elif e["t"] == "arc":
        arts.append(ax.add_patch(Arc(T(*e["c"]), 2 * e["r"], 2 * e["r"], theta1=e["a0"], theta2=e["a1"], color=col, lw=lw)))
    elif e["t"] == "text":
        ha, va = {"MIDDLE_LEFT": ("left", "center"), "MIDDLE_CENTER": ("center", "center"), "MIDDLE_RIGHT": ("right", "center"),
                  "LEFT": ("left", "baseline")}.get(e.get("j"), ("left", "center"))
        p = T(*e["p"])
        arts.append(ax.text(p[0], p[1], e["s"], fontsize=e["h"] / 0.716 * 72, ha=ha, va=va, rotation=e.get("rot", 0),
                            rotation_mode="anchor", color=col, family="Arial Narrow"))
    if clip is not None:
        for a in arts:
            a.set_clip_path(clip)


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    dpi = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    only = {int(v) for v in sys.argv[3:]}
    S = json.loads((J / "sheets.json").read_text())
    P = json.loads((J / "plan.json").read_text())
    for sh in S["sheets"]:
        if only and sh["n"] not in only:
            continue
        fig = plt.figure(figsize=(34, 22), dpi=dpi)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, 34)
        ax.set_ylim(0, 22)
        ax.set_aspect("equal")
        ax.axis("off")
        for r in sh["refs"]:
            a = math.radians(r["rot"])
            c, s_ = math.cos(a), math.sin(a)
            T = (lambda cx, cy, at, sc: (lambda x, y: (at[0] + ((x - cx) * c + (y - cy) * s_) / sc, at[1] + (-(x - cx) * s_ + (y - cy) * c) / sc)))(*r["ref"], r["at"], r["scale"])
            clip = Rectangle((r["at"][0] - r["clip"][0] / 2, r["at"][1] - r["clip"][1] / 2), r["clip"][0], r["clip"][1], transform=ax.transData)
            els = P["contours"] if r["model"] == "Existing Contours" else P["elements"]
            for e in els:
                e2 = dict(e)
                if e["t"] == "circle":
                    e2["_r"] = e["r"] / r["scale"]
                draw(ax, e2, P["levels"], T, clip)
        for e in sh["elements"]:
            draw(ax, e, S["levels"])
        fig.savefig(out / f"s{sh['n']:02d}.png", dpi=dpi)
        plt.close(fig)
        print("sheet", sh["n"])


if __name__ == "__main__":
    main()
