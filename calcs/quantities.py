"""Pay item quantities from the design files (layout_final.json, network.json after the clash fix).

The same quantities are later read back from the OpenRoads model (Item Types on each element) and compared.

Conventions (NYSDOT Standard Specifications Sec. 670 / 683 / 206, and assumptions stated on sheet 2):
  light standard, transformer base, foundation, luminaire: each pole.
  conduit 670.2602: trench runs between pull boxes, plus the riser from each pull box into its pole base or
    cabinet (RISER_FT), plus the fiber conduit outside bores. Bored sections are 683.94000304 (3 in. HDPE, spare room under pavement).
  trench 206.03: every trenched conduit run (one conduit per trench), incl. the 3 ft pull box to pole leg.
  cable: two conductors per circuit along every run it uses, SLACK_FT in each pull box it passes, the pole
    base loop (in and out through the riser) at each of its luminaires, 10 ft at the cabinet;
    #10 pole and arm cable (2 per pole) from the base fuse holders to the luminaire.
  ground wire #6: in every lighting conduit run and riser, with slack, from the services to every pole.
  underdeck luminaires (special item modeled on PIN-only 670.00910011): no pole or foundation; 1 in. galvanized
    steel conduit on the structure (670.2002) along each deck's chain and down the abutment, a NEMA 4 junction
    box at each luminaire (670.41090611), 2 #10 through the chain with slack in each box and a lead to each
    luminaire, #6 ground along it, and the riser from the toe pull box to the abutment.
  fiber: route length + 50 ft slack coil at each handhole + 30 ft at each end.
"""
from __future__ import annotations

import csv
import json
import math
import pathlib
import sys
from collections import defaultdict

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))
import network as N  # noqa: E402

OUT = HERE / "out"
FOUNDATION = ("670.0108", "FOUNDATION FOR LIGHT STANDARDS, 8 FEET LONG")
CABLE_ITEM = {"8": ("670.7005", "SINGLE CONDUCTOR CABLE, NUMBER 8 GAGE"),
              "6": ("670.7004", "SINGLE CONDUCTOR CABLE, NUMBER 6 GAGE"),
              "4": ("670.7003", "SINGLE CONDUCTOR CABLE, NUMBER 4 GAGE"),
              "10": ("670.7006", "SINGLE CONDUCTOR CABLE, NUMBER 10 GAGE")}
LUM_ITEM = {"L100": ("670.01101302", "LED HIGHWAY LUMINAIRE - 10-135 WATTS, TYPE III DISTRIBUTION, METALLIC TITANIUM"),
            "L172": ("670.01111302", "LED HIGHWAY LUMINAIRE - 136-180 WATTS, TYPE III DISTRIBUTION, METALLIC TITANIUM")}
UD_ITEM = ("670.00910011", "LED UNDERDECK LUMINAIRE")
STRUCT_CONDUIT = ("670.2002", "GALVANIZED STEEL CONDUIT, 1\"")
UD_JB = ("670.41090611", "GALVANIZED STEEL NEMA - 4 TYPE JUNCTION BOX SURFACE MOUNTED,6 IN X 6 IN X 4 IN")
CAMERA_POLE_FT = 40.0
FIBER_SLACK_HH, FIBER_SLACK_END = 50.0, 30.0
CABINET_FT = 10.0


ITEMS = {
    "670.15114510": ("TYPE S ALUMINUM LIGHT STANDARD 29 1/2 LF - 36 LF POLE, 14 3/4 LF SINGLE DAVIT ARM", "EACH"),
    "670.19": ("BREAKAWAY TRANSFORMER BASE (ALUMINUM)", "EACH"),
    FOUNDATION[0]: (FOUNDATION[1], "EACH"),
    **{v[0]: (v[1], "EACH") for v in LUM_ITEM.values()},
    UD_ITEM[0]: (UD_ITEM[1], "EACH"),
    UD_JB[0]: (UD_JB[1], "EACH"),
    STRUCT_CONDUIT[0]: (STRUCT_CONDUIT[1], "LF"),
    "670.2602": ("RIGID PLASTIC CONDUIT, 2\"", "LF"),
    "683.94000304": ("HDPE CONDUIT FOR TRENCHLESS INSTALLATION USING DIRECTIONAL DRILLING 3 INCHES", "LF"),
    "206.03": ("CONDUIT EXCAVATION AND BACKFILL INCLUDING SURFACE RESTORATION", "LF"),
    "670.3006": ("PULLBOXES 5 CUBIC FEET TO 7.5 CUBIC FEET, INSIDE VOLUME (LIGHTING)", "EACH"),
    "670.3020": ("PULLBOXES 10.1 CUBIC FEET TO 15 CUBIC FEET, INSIDE VOLUME (LIGHTING)", "EACH"),
    **{v[0]: (v[1], "LF") for v in CABLE_ITEM.values()},
    "670.7501": ("GROUND WIRE NO. 6 AWG", "LF"),
    "670.40230008": ("SERVICE CABINET", "EACH"),
    "670.40240008": ("FOUNDATIONS FOR SERVICE CABINET (LIGHTING)", "EACH"),
    "670.60": ("PHOTOELECTRIC CONTROLS", "EACH"),
    "683.03090010": ("CCTV IP NETWORK DOME CAMERA", "EACH"),
    "683.04104011": ("40 FEET CAMERA POLE", "EACH"),
    "683.03010010": ("CLOSED CIRCUIT TELEVISION (CCTV) FIELD EQUIPMENT SITE", "SITE"),
    "683.92201208": ("FIBER OPTIC CABLE - 12 FIBERS", "LF"),
    "680.96050304": ("SPLICE, FIBER OPTIC CABLE", "EACH"),
}


def ledger():
    """Pay quantities element by element, in the order the OpenRoads model is built:
    [{"id": element id, "kind": ..., "items": {item: quantity}}]. Element ids:
      LS-, TB-, FD-, LUM-<pole>    light standard (with its #10 pole and arm cable), transformer base,
                                   foundation, luminaire
      UD-<id>, SC-<tag>, JB-<tag>-<k>   underdeck luminaire, structure conduit (with its #10 and ground),
                                   junction box
      RUN-<from>-<to>              pull box to pull box conduit run: trench, conduit, bore, cable, ground
      RSR-<node>                   riser from a pull box (or the service) into the pole base, camera pole,
                                   cabinet or abutment: conduit, trench, ground, and the circuit's cable loop
      PB-<id>, HH-<k>              pull boxes, fiber handholes (with the fiber slack coil)
      FIB, SPL                     fiber conduit (with the fiber cable), splice at the existing pull box
      SVC-<id>, SVCF-<id>          service cabinet (photocell and the cable tails to the breakers), foundation
      CAMP, CAM                    camera pole (with the CCTV site and the camera circuit's pole cable), camera
    compute() adds these up, so the model and quantities.csv agree by construction; the OpenRoads report
    proves the model holds them."""
    lay = json.loads((OUT / "layout_final.json").read_text())
    net = json.loads((OUT / "network.json").read_text())
    poles = [p for p in lay["poles"] if p.get("kind", "pole") == "pole"]
    uds = [p for p in lay["poles"] if p.get("kind") == "underdeck"]
    struct = net.get("structure", [])
    E = {}

    def add(eid, kind, item, v):
        assert item in ITEMS, item
        e = E.setdefault(eid, {"id": eid, "kind": kind, "items": defaultdict(float)})
        e["items"][item] += v

    awg = {c["id"]: c["awg"] for c in net["circuits"] + [net["camera_circuit"]]}
    for p in poles:
        i = p["id"]
        add(f"LS-{i}", "light_standard", "670.15114510", 1)
        add(f"LS-{i}", "light_standard", CABLE_ITEM["10"][0], 2 * (p["pole_len"] + N.ARM_FT + 5.0))
        add(f"TB-{i}", "transformer_base", "670.19", 1)
        add(f"FD-{i}", "foundation", FOUNDATION[0], 1)
        add(f"LUM-{i}", "luminaire", LUM_ITEM[p["lum"]][0], 1)
    for p in uds:
        add(f"UD-{p['id']}", "underdeck_luminaire", UD_ITEM[0], 1)
    for st in struct:
        nl = len(st["luminaires"])
        assert st["junction_boxes"] == len(st["jb_xyz"]), st["tag"]
        sc = f"SC-{st['tag']}"
        add(sc, "structure_conduit", STRUCT_CONDUIT[0], st["structure_ft"])
        add(sc, "structure_conduit", CABLE_ITEM["10"][0], 2 * (st["structure_ft"] + nl * (N.UD_JB_SLACK + N.UD_LEAD_FT)))
        add(sc, "structure_conduit", "670.7501", st["structure_ft"] + nl * N.UD_JB_SLACK)
        for k in range(st["junction_boxes"]):
            add(f"JB-{st['tag']}-{k + 1}", "junction_box", UD_JB[0], 1)
    for r in net["runs"]:
        rid = f"RUN-{r['from']}-{r['to']}"
        add(rid, "conduit_run", "670.2602", r["trench_ft"])
        add(rid, "conduit_run", "206.03", r["trench_ft"])
        if r["bore_ft"] > 0:
            add(rid, "conduit_run", "683.94000304", r["bore_ft"])
        for c in r["circuits"]:
            add(rid, "conduit_run", CABLE_ITEM[awg[c]][0], 2 * (r["length_ft"] + N.SLACK_FT))
        add(rid, "conduit_run", "670.7501", r["length_ft"] + N.SLACK_FT)
    # risers: each pole's pull box, the camera pole's, each service, each structure's toe pull box
    risers = ([f"PB-{p['id']}" for p in poles] + [net["camera_circuit"]["load_pullboxes"][0]]
              + [s["id"] for s in net["services"]] + [f"PB-{st['tag']}" for st in struct])
    assert len(set(risers)) == len(risers)
    for node in risers:
        rid = f"RSR-{node}"
        add(rid, "riser", "670.2602", N.RISER_FT)
        add(rid, "riser", "206.03", N.PB_OFFSET)
        add(rid, "riser", "670.7501", N.RISER_FT)
    for c in net["circuits"]:
        for pb in c.get("load_pullboxes", c["members"]):
            assert f"RSR-{pb}" in E, pb
            add(f"RSR-{pb}", "riser", CABLE_ITEM[c["awg"]][0], 2 * 2 * N.RISER_FT)   # 2 conductors, in and out
    cam = net["camera_circuit"]
    add("CAMP", "camera_pole", "683.04104011", 1)
    add("CAMP", "camera_pole", "683.03010010", 1)
    add("CAMP", "camera_pole", CABLE_ITEM[cam["awg"]][0], 2 * (N.RISER_FT + CAMERA_POLE_FT + 10.0))
    add("CAM", "camera", "683.03090010", 1)
    for x in net["nodes"]:
        if x["kind"] == "pullbox":
            add(x["id"], "pull_box", "670.3006", 1)
    fb = sum(b1 - b0 for b0, b1 in net["fiber"]["bores"])
    fl = net["fiber"]["length_ft"]
    add("FIB", "fiber_conduit", "670.2602", fl - fb)
    add("FIB", "fiber_conduit", "206.03", fl - fb)
    if fb > 0:
        add("FIB", "fiber_conduit", "683.94000304", fb)
    add("FIB", "fiber_conduit", "683.92201208", fl + 2 * FIBER_SLACK_END)
    for k, _ in enumerate(net["fiber"]["handholes"]):
        add(f"HH-{k + 1}", "handhole", "670.3020", 1)
        add(f"HH-{k + 1}", "handhole", "683.92201208", FIBER_SLACK_HH)
    add("SPL", "splice", "680.96050304", 1)        # drop spliced into the county trunk at EX-FPB
    for s in net["services"]:
        add(s["id"], "service_cabinet", "670.40230008", 1)
    for s in net["services"]:
        sid = s["id"]
        add(sid, "service_cabinet", "670.60", 1)
        for c in net["circuits"] + [cam]:
            if c["service"] == s["id"]:
                add(sid, "service_cabinet", CABLE_ITEM[c["awg"]][0], 2 * CABINET_FT)
        add(sid.replace("SVC", "SVCF", 1), "service_foundation", "670.40240008", 1)
    out = []
    for e in E.values():
        out.append({"id": e["id"], "kind": e["kind"], "items": dict(e["items"])})
    return out


def compute(led=None):
    """Pay item totals: the ledger summed by item, LF rounded up to the next 5 ft."""
    q = defaultdict(float)
    for e in led if led is not None else ledger():
        for item, v in e["items"].items():
            q[item] += v
    rows = []
    for item in sorted(q):
        desc, unit = ITEMS[item]
        v = q[item]
        v = int(math.ceil(v / 5.0 - 1e-9) * 5) if unit == "LF" else int(round(v))   # LF rounded up to 5 ft
        rows.append({"item": item, "description": desc, "unit": unit, "quantity": v})
    return rows


def main():
    rows = compute()
    with open(OUT / "quantities.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["item", "description", "unit", "quantity"])
        w.writeheader(); w.writerows(rows)
    for r in rows:
        print(f"{r['item']:14s} {r['quantity']:>7} {r['unit']:5s} {r['description']}")


if __name__ == "__main__":
    main()
