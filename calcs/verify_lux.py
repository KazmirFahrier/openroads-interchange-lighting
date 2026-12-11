"""Check grids for the lighting layouts: every zone on the 5 ft design grid and the 1 ft check grid.

Run: python calcs/verify_lux.py  -> calcs/out/lux_check.json
"""
from __future__ import annotations

import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lighting as L  # noqa: E402

OUT = HERE / "out"


def poles(tag):
    lay = json.loads((OUT / f"layout_{tag}.json").read_text())
    return [L.from_dict(p) for p in lay["poles"]]


def main():
    Zs = L.zones()
    res = {}
    for tag in ("final", "first"):
        P = poles(tag)
        res[tag] = {}
        for step in (5.0, 1.0):
            t0 = time.time()
            r = L.evaluate(P, Zs, step=step)
            res[tag][f"{step:g} ft"] = r
            print(tag, f"{step:g} ft", f"{time.time() - t0:.0f}s",
                  {k: (v["avg_lux"], v["min_lux"], v["avg_min"], v["pass"]) for k, v in r.items()}, flush=True)
    (OUT / "lux_check.json").write_text(json.dumps(res, indent=1))
    failures = [
        f"{zone} ({grid})"
        for grid, results in res["final"].items()
        for zone, result in results.items()
        if not result["pass"]
    ]
    if failures:
        sys.exit("Final illuminance targets missed: " + ", ".join(failures))


if __name__ == "__main__":
    main()
