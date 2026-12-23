"""Interchange lighting warrant check (AASHTO Roadway Lighting Design Guide warranting system).

The AASHTO case wording used here is as reproduced in the TxDOT Highway Illumination Manual, Ch. 2
"Warrants" (cases SL-1 to SL-7 = AASHTO PIL-1 to PIL-3 and CIL-1 to CIL-4), and the case pairing follows
the NJDOT Design Manual - Roadway, Sec. 11.3.1 (partial: PIL-1 plus PIL-2, or PIL-3; complete: CIL-1 plus
CIL-2, CIL-3 or CIL-4). In the AASHTO wording each case stands alone, so the pairing is the stricter reading.
NYSDOT HDM 12.2 refers warrants to the NYSDOT Policy on Highway Lighting (1979), which has two warrants for
interchanges, either one being enough: CA-IL-1, crash based (night-to-day accident rate ratio of at least 2.5,
and 6 or more night accidents a year on average over 3 years), which the policy does not apply where there is no
crash data, and CA-IL-2, continuity with approaches that are already continuously lighted. The site is fictional
and its approaches are assumed to be unlighted, so neither is claimed.

Traffic (assumed): SR 917 32,000 AADT (both directions), ramps 4,000 to 6,000 each, CR 45 9,000. The volumes do
not balance: the ramps total 20,000, and two legs of CR 45 at 9,000 can supply 18,000 at most.
Area: suburban/rural fringe (the terrain site has scattered development and no lighted commercial area at
the interchange). Crash data: none (fictional site), so the crash-ratio cases cannot be evaluated.
Warrants indicate where lighting should be investigated; meeting one does not require lighting (FHWA
Lighting Handbook, Ch. 4).
"""
from __future__ import annotations

import json
import pathlib

OUT = pathlib.Path(__file__).resolve().parent / "out"
ADT = {"SR917": 32000, "CR45": 9000,
       "RAMP_A": 6000, "RAMP_B": 4000, "RAMP_C": 4000, "RAMP_D": 6000}   # A, D: peak-direction ramps
AREA = "suburban"
TH = {  # urban, suburban, rural
    "PIL-1 ramp ADT": (5000, 3000, 1000),
    "PIL-2 through-lane ADT": (25000, 20000, 10000),
    "CIL-1 ramp ADT": (10000, 8000, 5000),
    "CIL-2 crossroad ADT": (10000, 8000, 5000),
}


def main():
    ramps = sum(v for k, v in ADT.items() if k.startswith("RAMP"))
    vals = {"PIL-1 ramp ADT": ramps, "PIL-2 through-lane ADT": ADT["SR917"],
            "CIL-1 ramp ADT": ramps, "CIL-2 crossroad ADT": ADT["CR45"]}
    rows = []
    for k, th in TH.items():
        for i, area in enumerate(("urban", "suburban", "rural")):
            rows.append({"case": k, "area": area, "value": vals[k], "threshold": th[i], "met": vals[k] > th[i]})
    met = {(r["case"], r["area"]): r["met"] for r in rows}
    res = {}
    for area in ("urban", "suburban", "rural"):
        res[area] = {"partial (PIL-1 + PIL-2)": met[("PIL-1 ramp ADT", area)] and met[("PIL-2 through-lane ADT", area)],
                     "complete (CIL-1 + CIL-2)": met[("CIL-1 ramp ADT", area)] and met[("CIL-2 crossroad ADT", area)]}
    out = {"adt": ADT, "ramp_total": ramps, "area_used": AREA, "cases": rows, "result": res,
           "not_evaluated": ["PIL-3 / CIL-4 night-to-day crash ratio (no crash data, fictional site)",
                             "CIL-3 lighted development or lighted crossroad approaches (none at the site)"]}
    (OUT / "warrants.json").write_text(json.dumps(out, indent=1))
    print(f"ramp total {ramps:,}")
    for r in rows:
        print(f"{r['case']:24s} {r['area']:9s} {r['value']:>7,} > {r['threshold']:>7,}  {'MET' if r['met'] else 'no'}")
    print(res)


if __name__ == "__main__":
    main()
