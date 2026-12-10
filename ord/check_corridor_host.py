"""Host-side check of the OpenRoads corridors: every vertex of every 3D corridor feature (dumped by
ord/py/check_corridor.py) is projected onto its alignment and compared with the design section,
Align.z_at at that station and offset, less the layer depths below the top."""
import gzip
import json
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "ord"))
import model as M  # noqa: E402
from templates import DEPTH, top_points  # noqa: E402

NAME = {"SR917-NB": "SR917_NB", "SR917-SB": "SR917_SB", "RAMP-A": "RAMP_A", "RAMP-B": "RAMP_B",
        "RAMP-C": "RAMP_C", "RAMP-D": "RAMP_D", "CR45": "CR45"}


def main(path):
    p = pathlib.Path(path)
    d = json.loads(gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_text())
    A = M.aligns()
    report, worst = {}, {"offset": 0.0, "z": 0.0}
    for cn, c in sorted(d.items()):
        a = A[NAME[cn]]
        offs = {n: o for n, o, _ in top_points(M.kind(a.name))[0]}
        rows, zs = [], []
        vc = [(v[0] - L / 2, v[0] + L / 2) for v, L in zip(a.v[1:-1], a.vc) if L > 0]
        for f in c["features"]:
            base = f["name"].rstrip("12")
            layer = f["name"][len(base):]
            dz = -sum(v for k, v in DEPTH.items() if layer and int(k) <= int(layer))
            eo, ez, sts = [], [], []
            for x, y, z in f["pts"]:
                s, off = a.station_offset(x, y)
                if 0.5 < s < a.length - 0.5:
                    eo.append(off - offs[base])
                    ez.append(z - (a.z_at(s, off) + dz))
                    sts.append((s, z))
                    zs.append((abs(ez[-1]), s, f["name"]))
            # Vertices off the design elevation must all lie inside vertical curves: OpenRoads builds the 3D
            # features through a vertical curve from stroked points and interpolates the drops between them.
            outside = sum(1 for (st, _), e in zip(sts, ez)
                          if abs(e) > 0.001 and not any(b0 - 0.01 <= st <= b1 + 0.01 for b0, b1 in vc))
            rows.append({"feature": f["name"], "vertices": len(f["pts"]),
                         "max_offset_err_ft": float(np.abs(eo).max()), "max_z_err_ft": float(np.abs(ez).max()),
                         "vertices_off_design": int(sum(abs(e) > 0.001 for e in ez)),
                         "off_design_outside_vertical_curves": outside})
        mo = max(r["max_offset_err_ft"] for r in rows)
        mz = max(r["max_z_err_ft"] for r in rows)
        worst["offset"], worst["z"] = max(worst["offset"], mo), max(worst["z"], mz)
        top = sorted(zs, reverse=True)[:3]
        report[cn] = {"template_drops": c["drops"], "features": rows, "max_offset_err_ft": mo, "max_z_err_ft": mz}
        off_vc = sum(r["off_design_outside_vertical_curves"] for r in rows)
        worst["off_design_outside_vc"] = worst.get("off_design_outside_vc", 0) + off_vc
        print(f"{cn:9s} features {len(rows)} vertices {sum(r['vertices'] for r in rows):5d} "
              f"max offset error {mo:.4f} ft, max elevation error {mz:.4f} ft at sta {top[0][1]:.1f}; "
              f"{sum(r['vertices_off_design'] for r in rows)} vertices off design by > 0.001 ft, "
              f"{off_vc} of them outside vertical curves")
    print(f"all corridors: max offset error {worst['offset']:.4f} ft, max elevation error {worst['z']:.4f} ft; "
          f"{worst['off_design_outside_vc']} vertices off design outside vertical curves")
    out = ROOT / "calcs" / "out" / "corridor_check.json"
    out.write_text(json.dumps({"worst": worst, "corridors": report}, indent=1))
    return worst


if __name__ == "__main__":
    main(sys.argv[1])
