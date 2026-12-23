"""Write docs/design_report.md from the calculation outputs (calcs/out) and the OpenRoads logs (ord/logs), so every
number in the report comes from the same files as the sheets.

Run:  python calcs/report.py
"""
from __future__ import annotations

import csv
import json
import math
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import model as M  # noqa: E402

OUT = ROOT / "calcs" / "out"
LOGS = ROOT / "ord" / "logs"


# Section 10. Remove a row when its fix is in the calculations, the OpenRoads model and the plan set.
OPEN_ITEMS = [
    ["Bores under the SR 917 decks", "Two runs are bored where they pass under a deck, as if the deck were pavement at "
     "ground level: PB-J193 to PB-UNB (39 ft, no road above the conduit) and PB-L30 to PB-USB (about 28 of 70 ft)",
     "Leave the bridge spans out of `paved_parts` (`calcs/network.py`). At trench depth PB-J193 to PB-UNB then meets the "
     "underground power section, which `calcs/clash.py` reports, so its profile has to change too"],
    ["Foundation top", "4 in. above the ground at the center; higher at the downhill edge, with nothing left for the "
     "anchor bolts. All the way round, the ground falls 4.3 in. at L5 and 4.2 in. at L6, over the limit of R3",
     "Set the top from the lowest ground around the foundation, less the anchor bolt projection, or grade a pad; test R3 "
     "in every direction; then check the illuminance again"],
    ["Gore rule", "R1 lets poles stand on the outer side of an exit ramp within 164 ft of the gore (section 3)", "Agree the "
     "reading of HDM 12.5.1.2 with the reviewer; for a full circle, change R1 in `calcs/layout.py` and solve the layout "
     "again"],
    ["Circuit E4 ground wire", "#6 with #4 phase conductors that were increased for voltage drop; NEC 250.122(B) asks for "
     "a proportional increase, to #4", "Falls away with the next item"],
    ["Circuit E4 phase conductors", "Sized before the bends without pull boxes are merged, so slack is counted where "
     "there is none. With the slack at real pull boxes only, #6 gives 2.98%", "Size after `merge_bends` "
     "(`calcs/network.py`)"],
    ["Dip at EX-P-1", "The conduit already passed over the pipe with 0.89 ft clear. The profile always goes under, to "
     "7.3 ft deep; raising it 1.3 in. would give 1 ft clear with 28.7 in. of cover", "Try over the pipe first in "
     "`profile` (`calcs/clash.py`)"],
    ["Bore price", "683.94000304 averages $7.40 per LF, less than open trench, which is low for directional drilling",
     "Read the special specification for what the item pays for; add an item if drilling is paid separately"],
    ["Assumed traffic", "Ramp and CR 45 volumes do not balance (section 1)", "Choose volumes that balance"],
    ["Sheets", "Sheet 10 draws two conduits in the trench, the quantities have one; sheets 7 and 8 put the contactor in "
     "a different order; ground rods have no pay item; the fuse holders in the pole bases are not shown; sheet 9 gives "
     "R3 as the reveal", "Correct `ord/sheets_json.py` and print the sheets again"],
]


def J(name):
    return json.loads((OUT / name).read_text())


def table(head, rows, align=None):
    align = align or ["l"] * len(head)
    sep = ["---:" if a == "r" else ":---:" if a == "c" else "---" for a in align]
    lines = ["| " + " | ".join(head) + " |", "| " + " | ".join(sep) + " |"]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def f(x, n=0):
    return "undefined" if x is None else f"{x:,.{n}f}"


def log(name):
    return (LOGS / name).read_text()


def gore_distances(poles, keep=164.0):
    """Poles within `keep` ft of an exit ramp's physical gore, in any direction: [(distance, pole id)], nearest first."""
    gores = [g["xy"] for g in M.gores().values() if g["kind"] == "exit"]
    d = [(min(math.hypot(p["x"] - x, p["y"] - y) for x, y in gores), p["id"]) for p in poles]
    return sorted(q for q in d if q[0] < keep)


def low_edge_heights(poles, radius=1.0):
    """Height of the foundation top above the lowest ground around its edge, in. (72 directions): [(in., pole id)],
    highest first."""
    out = []
    for p in poles:
        low = min(float(M.ground(p["x"] + radius * math.cos(t), p["y"] + radius * math.sin(t)))
                  for t in (2 * math.pi * k / 72 for k in range(72)))
        out.append((12 * (p["foundation_top"] - low), p["id"]))
    return sorted(out, reverse=True)


def main():
    W, L, C, N = J("warrants.json"), J("lux_check.json"), J("clash.json"), J("network.json")
    F, F0, K, I = J("layout_final.json"), J("layout_first.json"), J("corridor_check.json"), J("item_type_check.json")
    est = list(csv.DictReader(open(OUT / "estimate.csv", newline="")))
    tot = list(csv.DictReader(open(OUT / "estimate_totals.csv", newline="")))
    qty = {r["item"]: r for r in csv.DictReader(open(OUT / "quantities.csv", newline=""))}
    notes = J("estimate_notes.json")
    poles = [p for p in F["poles"] if p.get("kind", "pole") == "pole"]
    under = [p for p in F["poles"] if p.get("kind") == "underdeck"]
    poles0 = [p for p in F0["poles"] if p.get("kind", "pole") == "pole"]
    bad0 = {p: [k.split(" ")[0] for k, v in c.items() if not v[0]] for p, c in F0["checks"].items()}
    bad0 = {p: b for p, b in bad0.items() if b}
    bad = {p: [k for k, v in c.items() if not v[0]] for p, c in F["checks"].items() if any(not v[0] for v in c.values())}
    total = int(next(r["amount"] for r in tot if r["line"] == "Total"))
    terrain = re.search(r"after EG .* (\d+) (\d+)", log("fix_terrain_name.log"))
    pts, tri = int(terrain.group(1)), int(terrain.group(2))
    sheets_log = log("build_sheets.log")
    sheet_counts = re.findall(r"^(\d\d [^\n]*?) elements (\d+) failed (\d+)", sheets_log, re.M)
    worst_probe = re.search(r"worst reference probe error, in\. ([\d.]+)", sheets_log).group(1)
    plan_log = log("build_plan.log")
    plan_counts = re.findall(r"^(Existing Contours|Lighting Plan) elements (\d+) failed (\d+)", plan_log, re.M)
    nbs = re.search(r"named boundaries in the plan model \[(.*)\]", plan_log).group(1).count("'") // 2
    geo = [ln for ln in log("check_geometry.log").splitlines() if ": definition" in ln]

    design_grid = L["final"]["5 ft"]
    check_grid = L["final"]["1 ft"]
    if not design_grid or design_grid.keys() != check_grid.keys():
        raise ValueError("Final illuminance grids must cover the same nonempty set of zones")
    zone_pass = {name: result["pass"] and check_grid[name]["pass"] for name, result in design_grid.items()}
    passed = sum(zone_pass.values())
    zone_count = len(zone_pass)
    coverage = f"All {zone_count}" if passed == zone_count else f"{passed} of {zone_count}"

    o = []
    w = o.append
    w("# SR 917 / CR 45 Interchange: Highway Lighting and CCTV\n")
    w("Design report for the portfolio plan set `pdf/SR917_CR45_Plan_Set.pdf`. Portfolio project, not for construction. "
      "The route names are fictional; the terrain is real NYS LiDAR and the existing utilities are assumed. "
      "Generated by `calcs/report.py` from `calcs/out` and `ord/logs`.\n")
    w("## Summary\n")
    w(table(["Item", "Result"], [
        ["Scope", "Partial interchange lighting (4 gores, 2 ramp terminals, CR 45 between them, both underpasses), "
                  "1 CCTV camera with fiber to the existing county pull box, 2 services"],
        ["Warrant", "Partial interchange lighting warranted (PIL-1 and PIL-2 met, suburban)"],
        ["Luminaires", f"{len(poles)} Type S light standards with LED Type III luminaires, {len(under)} LED underdeck luminaires"],
        ["Illuminance", f"{coverage} zones meet the RP-8-22 average and uniformity targets on the 5 ft "
                        "design grid and the 1 ft check grid"],
        ["Pole placement", f"All {len(poles)} poles pass the 3D placement rules (R1 to R6 and R8) and the clear zone "
                           "check, as defined in section 3; R1 and R3 have open points (section 10)"],
        ["Electrical", f"{len(N['circuits'])} lighting circuits at 240 V and 1 camera circuit at 120 V; worst voltage drop "
                       f"{max(c['vd_pct'] for c in N['circuits'] + [N['camera_circuit']]):.2f}% (limit 3%)"],
        ["Clash check", f"{len(C['before'])} found with the conduit at standard depth, {len(C['after'])} after "
                        f"{len(C['conduit_dips'])} conduit dips under drainage pipes"],
        ["Quantities", f"{len(est)} pay items; all {len(I['items'])} read back from the OpenRoads model match the "
                       f"quantity table ({I['elements_in_model']} elements, {I['pay_item_instances']} pay item instances)"],
        ["Engineer's estimate", f"${f(total)} (items, 4% mobilization, 10% contingency)"],
    ]))
    w("")

    # 1 warrants
    w("## 1. Lighting warrants\n")
    w("AASHTO Roadway Lighting Design Guide warranting system, with the case wording as reproduced in the TxDOT Highway "
      "Illumination Manual (Ch. 2) and the case pairing of the NJDOT Design Manual - Roadway (Sec. 11.3.1): partial "
      "interchange lighting needs PIL-1 and PIL-2 (or PIL-3); complete lighting needs CIL-1 and CIL-2 (or CIL-3 or "
      "CIL-4). In the AASHTO wording each case stands alone, so the pairing is the stricter reading.\n")
    w("NYSDOT HDM 12.2 refers warrants to the [NYSDOT Policy on Highway Lighting]"
      "(https://dot.ny.gov/document/policy-highway-lighting) (December 1979). It has two warrants for "
      "interchanges, and either one is enough. CA-IL-1 is crash based: a night-to-day accident rate ratio of at least "
      "2.5 and an average of 6 or more night accidents a year over 3 years. CA-IL-2 is for continuity, where approach "
      "roads are already continuously lighted. A fictional site has no crash data, and without it the policy does not "
      "apply CA-IL-1. The approaches are assumed to be unlighted, so CA-IL-2 is not met. Neither New York warrant is "
      "claimed here; the result below is for the AASHTO cases.\n")
    adt = W["adt"]
    w(f"Traffic (AADT): SR 917 {f(adt['SR917'])}, CR 45 {f(adt['CR45'])}, ramps A to D "
      f"{f(adt['RAMP_A'])} / {f(adt['RAMP_B'])} / {f(adt['RAMP_C'])} / {f(adt['RAMP_D'])} (total {f(W['ramp_total'])}). "
      f"Area type used: {W['area_used']}.\n")
    if W["ramp_total"] > 2 * adt["CR45"]:
        w(f"The assumed volumes do not balance: every ramp trip uses CR 45, and two legs at {f(adt['CR45'])} supply "
          f"{f(2 * adt['CR45'])} at most, less than the ramp total. The suburban ramp cases stay met at "
          f"{f(2 * adt['CR45'])}.\n")
    w(table(["Case", "Area", "Value", "Threshold", "Met"],
            [[c["case"], c["area"], f(c["value"]), f(c["threshold"]), "yes" if c["met"] else "no"] for c in W["cases"]],
            ["l", "l", "r", "r", "c"]))
    w("")
    res = W["result"][W["area_used"]]
    w(f"Result ({W['area_used']}): " + "; ".join(f"{k}: {'warranted' if v else 'not warranted'}" for k, v in res.items())
      + ". Complete lighting is also warranted here; the program scope is partial interchange lighting. Not evaluated: "
      + "; ".join(W["not_evaluated"]) + ".\n")

    # 2 illuminance
    w("## 2. Illuminance\n")
    w("Criteria: ANSI/IES RP-8-22 as reproduced in WisDOT TEOpS 11-4 (April 2024). RP-8-25 is not public; check these "
      "values against it before any real use. Gores: partial interchange lighting, expressway, R3 pavement, 9 lux "
      "average maintained, average/minimum 3.0. Ramp terminals: lit as an intersection of two collectors, low "
      "pedestrian activity, 12 lux, 4.0. CR 45 between the terminals and under both decks: collector, 6 lux, 4.0.\n")
    w("Method (`calcs/lighting.py`): point by point, E = I(C, gamma) cos(gamma) / d^2 x LLF for every luminaire at every "
      "grid point, from the manufacturers' IES files (type C photometry), light loss factor 0.85 (LLD 0.95 x LDD 0.90). "
      "Each grid point takes the finished grade of its own roadway. The SR 917 decks block light: a ray that passes "
      "through a deck slab adds nothing. Design grid 5 ft; every zone is checked again on a 1 ft grid.\n")
    rows = []
    for k, v in design_grid.items():
        v1 = check_grid[k]
        rows.append([k, f(v["area_sf"]), f(v["avg_lux"], 1), f(v["min_lux"], 1), f(v["avg_min"], 2), f(v["max_min"], 2),
                     f(v1["avg_lux"], 1), f(v1["avg_min"], 2), f"{v['target_lux']:g} / {v['target_ratio']:g}",
                     "yes" if zone_pass[k] else "NO"])
    w(table(["Zone", "Area (sf)", "Avg (lux)", "Min (lux)", "Avg/min", "Max/min", "Avg, 1 ft grid", "Avg/min, 1 ft grid",
             "Target (lux / ratio)", "Pass"], rows, ["l", "r", "r", "r", "r", "r", "r", "r", "c", "c"]))
    w("")

    # 3 placement
    w("## 3. Pole placement (3D checks)\n")
    w("Each pole is checked against the LiDAR ground and the finished-grade model (`calcs/layout.py`): R1 no pole in "
      "the gore area of an exit ramp (between the main road and the ramp, or straight ahead of the nose) within 164 ft "
      "(50 m) of the physical gore (HDM 12.5.1.2); R2 side slope ahead of the breakaway base 1:6 or flatter (HDM "
      "12.4.2.1 B); R3 ground fall across the 2 ft foundation 4 in. or less, in the four compass directions (for the "
      "4 in. limit of HDM 12.4.2.1 B); R4 none in the median (HDM 12.5.1); R5 clear of all pavement; R6 at "
      "least 10 ft from the existing overhead line; R8 at least 10 ft from a bridge deck with the luminaire reachable; "
      "and the clear zone (inside it the base is breakaway). There is no R7.\n")
    w(f"The first layout, solved for illuminance only, used {len(poles0)} poles and put {len(bad0)} of them in breach of a "
      f"placement rule ({', '.join(f'{p} {'+'.join(b)}' for p, b in bad0.items())}). The final layout, solved with the rules "
      f"as constraints, uses {len(poles)} poles and {len(under)} underdeck luminaires; "
      + ("every pole passes every rule." if not bad else f"rule breaches remain: {bad}.") + "\n")
    near, low = gore_distances(poles), low_edge_heights(poles)
    rev = [F["checks"][p["id"]]["R3 reveal <= 4 in."][1] for p in poles]
    slopes = [float(F["checks"][p["id"]]["R2 approach slope 1:6 or flatter"][1].split(":")[1]) for p in poles]
    oh = [float(F["checks"][p["id"]]["R6 overhead line >= 10 ft"][1]) for p in poles]
    inside = sum(1 for p in poles if "inside" in F["checks"][p["id"]]["clear zone"][1])
    w(table(["Check", "Governing value"], [
        ["Ground fall across the foundation (R3)", f"{max(rev):.1f} in. (limit 4 in.)"],
        ["Foundation top above the ground", f"4 in. at the center; up to {low[0][0]:.1f} in. at the downhill edge ({low[0][1]})"],
        ["Closest pole to an exit gore, any side", f"{near[0][0]:.0f} ft ({near[0][1]})" if near else "over 164 ft"],
        ["Steepest slope ahead of a base", f"1:{min(slopes):.1f} (limit 1:6)"],
        ["Closest pole to the overhead line", f"{min(oh):.0f} ft (limit 10 ft)"],
        ["Poles inside the clear zone", f"{inside} of {len(poles)}, all on breakaway transformer bases (670.19)"],
        ["Mounting height", f"{min(p['mh'] for p in poles):.1f} to {max(p['mh'] for p in poles):.1f} ft, poles "
                            f"{min(p['pole_len'] for p in poles):g} to {max(p['pole_len'] for p in poles):g} ft"],
    ]))
    if near:
        w(f"\nR1 does not reject poles on the outer side of a ramp. {len(near)} poles stand there within 164 ft of an exit "
          f"gore: {', '.join(f'{p} ({d:.0f} ft)' for d, p in near)}. HDM 12.5.1.2 can be read as a full circle around the "
          "gore; on that reading these poles would have to move.")
    if low[0][0] > 4.0:
        w(f"\nThe foundation top is set 4 in. above the ground at its center, so on a slope the downhill edge stands higher, "
          f"more than the 4 in. that HDM 12.4.2.1 B allows for the foundation and its anchor bolts: over 5 in. at "
          f"{sum(h > 5.0 for h, _ in low)} of {len(poles)} poles. See section 10.")
    w("\nSections through five poles and one underdeck luminaire, drawn from the LiDAR ground and the finished-grade model, are on sheet 09.\n")

    # 4 electrical
    w("## 4. Electrical\n")
    w("Two 120/240 V, 1 phase, 3 wire services on CR 45, each with a meter, a 2P 60 A main, 2P 20 A lighting branch "
      "breakers and a lighting contactor switched by a photocell. Luminaires run at 240 V. Voltage drop: copper THWN-2 at "
      "75 C, power factor 0.95, each luminaire's load at its pull box, limit 3% to the farthest luminaire. Conduit fill: "
      "conductor area over conduit area, limit 40% (NEC Chapter 9, Table 1).\n")
    w(table(["Service", "Location", "Luminaires", "Lighting (W)", "Total (VA)", "Amps at 240 V", "Main", "Circuits"],
            [[s["id"], f"CR 45 STA {int(s['sta'] // 100)}+{s['sta'] % 100:05.2f}, {s['off']:.1f}' RT", s["luminaires"],
              f(s["lighting_w"]), f(s["total_va"]), f(s["amps_240"], 2), s["main_breaker"], ", ".join(s["branch_circuits"])]
             for s in N["services"]], ["l", "l", "r", "r", "r", "r", "l", "l"]))
    cam = N["camera_circuit"]
    sv = next(s for s in N["services"] if s["id"] == cam["service"])
    w(f"\nAmps at 240 V is the total VA over 240 V. The 120 V camera circuit loads one leg of {sv['id']}, which carries "
      f"{sv['lighting_w'] / 0.95 / 240 + cam['amps']:.1f} A.\n")
    w(table(["Circuit", "Service", "Units", "Wire", "Load (A)", "Farthest (ft)", "VD (V)", "VD (%)", "Worst at", "Breaker"],
            [[c["id"], c["service"], len(c["members"]), f"#{c['awg']}", f(c["amps"], 2), f(c["farthest_ft"]), f(c["vd_v"], 2),
              f(c["vd_pct"], 2), c["worst_at"], c["breaker"]] for c in N["circuits"] + [N["camera_circuit"]]],
            ["l", "l", "r", "c", "r", "r", "r", "r", "l", "l"]))
    w("")
    runs = N["runs"]
    bores = [r for r in runs if r["bore_ft"] > 0]
    t = N["totals"]
    w(f"Conduit network (`calcs/network.py`): {len(runs)} runs between {t['pullboxes']} pull boxes and the services, "
      f"{f(t['trench_ft'])} ft of 2 in. RPC in trench at 30 in. cover and {f(t['bore_ft'])} ft of 3 in. HDPE in "
      f"{len(bores)} trenchless crossings. Highest conduit fill {max(r['fill_pct'] for r in runs):.1f}%; longest pull "
      f"box to pull box run {max(r['length_ft'] for r in runs):.0f} ft. Each conduit carries a #6 bare equipment "
      "grounding conductor; each light standard foundation and each service has a ground rod.\n")
    st = N["structure"]
    w("Underdeck luminaires: " + "; ".join(
        f"{s['deck']}: {', '.join(s['luminaires'])}, {s['structure_ft']:.0f} ft of 1 in. galvanized steel conduit on the "
        f"structure (670.2002) to a pull box at the slope toe" for s in st) + ".\n")

    # 5 CCTV
    w("## 5. CCTV and fiber\n")
    fb = N["fiber"]
    w(f"One IP dome camera on a 40 ft camera pole right of Ramp A, outside the clear zones, with a field equipment "
      f"cabinet on the pole. Power: circuit {N['camera_circuit']['id']} from {N['camera_circuit']['service']} (120 V, "
      f"{N['camera_circuit']['breaker']}, ahead of the lighting contactor). Fiber: {fb['length_ft']:,.1f} ft of 2 in. "
      f"conduit with {len(fb['handholes'])} handholes to the existing county fiber pull box {fb['to']}, where the 12-fiber "
      f"cable is spliced; cable {f(int(qty['683.92201208']['quantity']))} LF including the slack coils (sheet 10).\n")

    # 6 clash
    w("## 6. Clash check\n")
    w("`calcs/clash.py` checks the proposed work in 3D (foundations, pull boxes, service pads, the camera pole foundation, "
      "every conduit run and the fiber conduit with its profile) against the existing drainage pipes and structures, "
      "the existing utility poles and the underground section of the existing power line, with a 1 ft clearance criterion (hard clash: overlap; soft clash: closer than 1 ft). "
      "It runs on the same geometry that builds the OpenRoads model (`ord/json/model.json`); OpenRoads' own utility "
      "clash detection was not used.\n")
    w(table(["Stage", "Element", "With", "Clearance (ft)", "Type"],
            [["Conduit at 30 in. cover", c["element"], c["with"], f(c["clearance_ft"], 2), c["type"]] for c in C["before"]]
            + [["After the dips", "-", "-", "-", f"{len(C['after'])} clashes"]], ["l", "l", "l", "r", "l"]))
    if "closest_to_underground_power" in C:
        q = C["closest_to_underground_power"]
        w(f"\nThe closest element to the underground power section is {q['element']}, {q['clearance_ft']:.2f} ft clear.")
    w("\nWhere a conduit would not clear a pipe by 1 ft, it dips under the pipe for 5 ft each side with 1:1 transitions:\n")
    w(table(["Run", "Pipe", "Station on run (ft)", "Conduit CL el.", "Pipe bottom el.", "Depth to CL (ft)"],
            [[d["run"], d["pipe"], f(d["station_ft"], 1), f(d["conduit_cl"], 2), f(d["pipe_bottom"], 2), f(d["cover_ft"], 2)]
             for d in C["conduit_dips"]], ["l", "l", "r", "r", "r", "r"]))
    deep = [d for d in C["conduit_dips"] if d["cover_ft"] > 5.0]
    if deep:
        w(f"\nDeeper than 5 ft, where OSHA 29 CFR 1926.652 requires trench protection: {', '.join(d['run'] for d in deep)}. "
          "The estimate has no separate item for it.")
    w("")

    # 7 estimate
    w("## 7. Quantities and engineer's estimate\n")
    w("Unit prices (`calcs/price.py`): NYSDOT Pay Item Catalog bid history, statewide quantity-weighted average of the "
      "low bids let from 12/01/2023 to 12/10/2026, after dropping low bids outside 0.2 to 5 times the median. "
      "Mobilization 4% of the items, contingency 10% of the items and mobilization.\n")
    w(table(["Item", "Description", "Unit", "Quantity", "Unit price ($)", "Amount ($)"],
            [[r["item"], r["description"], r["unit"], f(int(r["quantity"])), r["unit_price"], r["amount"]] for r in est],
            ["l", "l", "c", "r", "r", "r"]))
    w("")
    w(table(["", "Amount ($)"], [[r["line"], f(int(r["amount"]))] for r in tot], ["l", "r"]))
    w("\nPricing notes:\n")
    w("\n".join(f"- {n}" for n in notes) + "\n")

    # 8 model
    w("## 8. OpenRoads model and checks\n")
    w("OpenRoads Designer 2026 (26.00.01.118), Bentley Education license, built by Python scripts run inside it "
      "(`ord/py`) from the JSON files in `ord/json`. NAD83 / New York West (US survey ft), EPSG 2262; elevations NAVD88 "
      "ft.\n")
    w(table(["File", "Contents", "Check"], [
        ["SR917_CR45_Terrain.dgn", f"Terrain model EG: {f(pts)} points, {f(tri)} triangles", "Built from the LiDAR points "
         "(`ord/logs/fix_terrain_name.log`)"],
        ["SR917_CR45_Geometry.dgn", f"{len(geo)} alignments with profiles and stationing",
         "Lengths match the design to 0.001 ft; profiles match at 101 stations each (`check_geometry.log`)"],
        ["SR917_CR45_Corridor.dgn", f"{len(K['corridors'])} corridors from 3 project templates",
         f"Every 3D feature vertex against the design sections: offsets within {K['worst']['offset']:.4f} ft, "
         f"elevations within {K['worst']['z']:.3f} ft (differences only inside vertical curves; "
         f"{K['worst']['off_design_outside_vc']} outside them) (`calcs/out/corridor_check.json`)"],
        ["SR917_CR45_ExUtilities.dgn", "Existing drainage, overhead line and its underground section, bridge decks and "
         "girders, county fiber pull box (assumed)", "Referenced with the corridors and terrain (`refs.log`)"],
        ["SR917_CR45_Lighting.dgn", f"3D lighting and ITS model, {I['elements_in_model']} elements with pay item and asset "
         f"Item Types; 2D models {' and '.join(f"'{c[0]}' ({c[1]} elements)" for c in plan_counts)} and {nbs} named "
         "boundaries",
         f"Item Type report read back: {I['pay_item_instances']} pay item instances, all {len(I['items'])} items match "
         "(`ord/logs/items_lighting.csv`, `ord/compare_items.py`)"],
        ["SR917_CR45_Sheets.dgn", f"{len(sheet_counts)} sheet models, ANSI D, "
         f"{f(sum(int(c[1]) for c in sheet_counts))} elements",
         f"{sum(int(c[2]) for c in sheet_counts)} failed; each plan reference checked by mapping a model point through "
         f"its transform: worst error {float(worst_probe):.4f} in. (`build_sheets.log`)"],
    ]))
    w("\nThe 3D model was also checked visually from OpenRoads renders (`ord/renders`): poles, davit arms over their "
      "roadways, pole bases, risers, the conduit dip under EX-P-5, the underdeck luminaires on their girder brackets and "
      "the camera pole. The plan set was printed from the sheet models to PDF in OpenRoads and merged with "
      "`ord/merge_pdfs.py`; the Education license stamps each page 'Academic use only'.\n")

    # 9 limits
    w("## 9. Limitations\n")
    w("\n".join([
        "- Portfolio exercise, not for construction. Route names are fictional; the existing drainage, overhead line, "
        "underground section and county fiber pull box are assumed.",
        "- RP-8 values are from RP-8-22 as reproduced by WisDOT; confirm against the current RP-8 before real use.",
        "- No crash data, so the crash-based warrant cases were not evaluated.",
        "- Unit prices are statewide bid averages, not a site-specific estimate; thinly bid items are listed in the "
        "pricing notes.",
        "- NYSDOT standard sheets are referenced by number (sheet 11) and not reproduced.",
        "- The clash check is the project's own 3D check, not OpenRoads' utility clash detection.",
        "- Not done: a glare (veiling luminance) check, a comparison with a commercial lighting program, a camera view "
        "study, available fault current, soil and wind checks of the foundations, and work zone traffic control plans.",
    ]) + "\n")

    # 10 open items: known points whose fix changes the OpenRoads model or the sheets
    w("## 10. Open items for the next issue\n")
    w("Found in review after the plan set was printed. Each fix changes the OpenRoads model, the sheets or the assumed "
      "inputs, so the calculations, the model and the plan set have to be updated together.\n")
    w(table(["Item", "Finding", "Change"], OPEN_ITEMS))
    w("")
    (ROOT / "docs" / "design_report.md").write_text("\n".join(o))
    print("docs/design_report.md", len("\n".join(o)), "chars")


if __name__ == "__main__":
    main()
