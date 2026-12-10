"""Quick look at json/plan.json (Mac only): the plan graphics and the windows, colored by level."""
import json, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle
d = json.load(open("ord/json/plan.json"))
COL = {0: "k", 9: "#bbbbbb", 8: "#888888", 6: "#e07000", 5: "#8000a0", 3: "r"}
box = [float(v) for v in sys.argv[1:5]] if len(sys.argv) > 4 else None
out = sys.argv[5] if len(sys.argv) > 5 else "build/preview_plan.png"
fig, ax = plt.subplots(figsize=(14, 14), dpi=110)
for e in d["contours"] + d["elements"]:
    c, w, st, _ = d["levels"][e["lv"]]
    col = COL.get(c, "k"); lw = 0.3 + 0.5 * w
    ls = "-" if st in (0,) else "--"
    if e["t"] in ("line", "lstr", "shape"):
        p = e["p"] + ([e["p"][0]] if e["t"] == "shape" else [])
        ax.plot([q[0] for q in p], [q[1] for q in p], color=col, lw=lw, ls=ls)
    elif e["t"] == "circle":
        ax.add_patch(Circle(e["c"], e["r"], fill=False, color=col, lw=lw))
for w in d["windows"] + [d["strip"]]:
    p = w["corners"] + [w["corners"][0]]
    ax.plot([q[0] for q in p], [q[1] for q in p], "b-", lw=1.5)
    ax.text(*w["center"], w["name"], color="b", fontsize=9, ha="center")
ax.set_aspect("equal")
if box:
    ax.set_xlim(box[0], box[2]); ax.set_ylim(box[1], box[3])
plt.savefig(out, bbox_inches="tight")
