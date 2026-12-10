"""Existing closed drainage along the ramps (fictional, about ten pipes and inlets), placed on the real ground.

At each ramp's sag (lowest point of its profile, away from the terminals) there is a drop inlet in the ditch on
the side where the ground is lower, a cross culvert under the ramp to an end section on the other side, and an
upstream ditch inlet with a pipe running along the ditch to the sag inlet. Ditch lines are the lowest LiDAR
ground between 18 and 50 ft from the ramp trace. Inverts: 3.5 ft below the ditch at drop inlets, pipes at
1.0% minimum (steeper where the ground falls more), cross culverts 24 in. RCP, ditch pipes 18 in. RCP.

Usage: python src/drainage.py  (writes data/drainage.json)
"""
from __future__ import annotations

import json
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import model as M  # noqa: E402

# ramp -> station of the sag culvert (ft), direction to the upstream inlet along the ramp (+1 ahead, -1 back)
SAGS = {"RAMP_A": (790.0, -1), "RAMP_B": (170.0, +1), "RAMP_C": (1000.0, -1), "RAMP_D": (150.0, +1)}
UPSTREAM = 180.0
INLET_DEPTH = 3.5


def ditch(a, s, side):
    offs = np.arange(18, 50.5, 1.0) * side
    z = [M.ground(*a.xy(s, o)) for o in offs]
    i = int(np.argmin(z))
    return float(offs[i]), float(z[i])


def main():
    A = M.aligns()
    inlets, pipes = [], []
    n_in, n_p = 0, 0
    for r, (s0, d) in SAGS.items():
        a = A[r]
        oR, zR = ditch(a, s0, +1)
        oL, zL = ditch(a, s0, -1)
        side, o_in, z_in, o_out = (+1, oR, zR, oL) if zR <= zL else (-1, oL, zL, oR)
        n_in += 1
        sag = {"id": f"EX-DI-{n_in}", "type": "drop inlet, 2 x 3 ft", "align": r, "sta": s0, "off": o_in,
               "xy": [float(v) for v in a.xy(s0, o_in)], "rim": round(z_in, 2), "invert": round(z_in - INLET_DEPTH, 2)}
        inlets.append(sag)
        # cross culvert to the other side
        x_out, y_out = a.xy(s0, o_out)
        L = abs(o_in - o_out)
        inv_out = sag["invert"] - max(0.01 * L, 0.0)
        n_p += 1
        pipes.append({"id": f"EX-P-{n_p}", "type": "24 in. RCP cross culvert", "dia_in": 24, "from": sag["id"],
                      "to": f"EX-ES-{n_in}", "xy0": sag["xy"], "xy1": [float(x_out), float(y_out)],
                      "inv0": sag["invert"], "inv1": round(inv_out, 2)})
        inlets.append({"id": f"EX-ES-{n_in}", "type": "end section, 24 in.", "align": r, "sta": s0, "off": o_out,
                       "xy": [float(x_out), float(y_out)], "rim": round(M.ground(x_out, y_out), 2), "invert": round(inv_out, 2)})
        # upstream ditch inlet and the ditch pipe to the sag inlet
        s1 = s0 + d * UPSTREAM
        o1, z1 = ditch(a, s1, side)
        n_in += 1
        up = {"id": f"EX-DI-{n_in}", "type": "drop inlet, 2 x 3 ft", "align": r, "sta": s1, "off": o1,
              "xy": [float(v) for v in a.xy(s1, o1)], "rim": round(z1, 2),
              "invert": round(max(z1 - INLET_DEPTH, sag["invert"] + 0.01 * UPSTREAM), 2)}
        inlets.append(up)
        n_p += 1
        pipes.append({"id": f"EX-P-{n_p}", "type": "18 in. RCP ditch pipe", "dia_in": 18, "from": up["id"], "to": sag["id"],
                      "xy0": up["xy"], "xy1": sag["xy"], "inv0": up["invert"], "inv1": sag["invert"]})
    out = {"note": "Existing drainage, fictional, placed on the LiDAR ground (see src/drainage.py).",
           "structures": inlets, "pipes": pipes}
    (ROOT / "data" / "drainage.json").write_text(json.dumps(out, indent=1))
    print(len(inlets), "structures,", len(pipes), "pipes")
    for p in pipes:
        print(p["id"], p["type"], p["inv0"], p["inv1"])


if __name__ == "__main__":
    main()
