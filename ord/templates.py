"""Project corridor templates for the OpenRoads model, written as OpenRoads template XML.

The three typical sections come from src/model.py (SECTION) and match Align.z_at exactly:
  SR 917 barrels: one-way 2% cross slope down to the right, pivoting about the left (median) edge of the
    traveled way, which carries the profile grade line; lanes -12 to +12 ft, shoulders -16 to +22 ft.
  Ramps: one-way 2% the same way; lanes -7 to +7 ft, shoulders -11 to +15 ft.
  CR 45: normal crown about the trace, 2% both ways; lanes and shoulders to +/-11 and +/-16 ft.
Offsets are from the traced alignment, + right of travel. The template origin rides on the alignment and its
active profile, so the profile grade point sits at (pivot offset, 0) and the trace at the slope below it.

Pavement only (10 in. asphalt over 12 in. subbase), no end conditions: the roadway exists and is in the LiDAR
terrain; roadway design is out of scope, so the corridor models the existing pavement surface that the
lighting calculations and pole stations use.

Template XML is in metres (OpenRoads stores templates in metres even in an imperial library).
Writes ord/json/templates.json: {template name: xml}.
"""
from __future__ import annotations

import json
import pathlib
import sys
import uuid
from xml.sax.saxutils import quoteattr

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from model import SECTION  # noqa: E402

FT = 1200.0 / 3937.0
SLOPE = 0.02
DEPTH = {"1": 10.0 / 12, "2": 12.0 / 12}          # asphalt, then subbase (ft)
STYLE = {"EOS": "TL_Edge of Shld", "EOP": "TL_Edge of Pavt", "CL": "TL_Centerline"}
STYLE_PATH = "Linear\\Template Points\\Pavement\\"
NAMES = {"SR917": "SR 917 Barrel - One-Way 2%", "RAMP": "Ramp - One-Way 2%", "CR45": "CR 45 - Normal Crown 2%"}
DESC = {"SR917": "Two 12 ft lanes, 4 ft left and 10 ft right shoulders, one-way 2% about the left edge of travel",
        "RAMP": "One 14 ft lane, 4 ft left and 8 ft right shoulders, one-way 2% about the left edge of travel",
        "CR45": "Two 11 ft lanes, 5 ft shoulders, normal crown 2%"}
LABEL = {"EOS": "Shoulder", "EOP": "Lane", "CL": "Trace"}
NS = uuid.UUID("6f1c4b7e-3a52-4d0e-9a8e-917045000000")


def f(v):
    return f"{v:.9f}"


def point(name, style, x, y, cons, top=True, subgrade=""):
    c = "".join(
        f'<Constraint type="{t}" value="{f(v)}"'
        + (f' parent="{p}"' if p else "")
        + (f' parametricLabel={quoteattr(lab)}' if lab else "")
        + "/>"
        for t, v, p, lab in cons)
    return (f'<Point name="{name}" featureName="" style={quoteattr(style)} stylePath={quoteattr(STYLE_PATH)} '
            f'includeInSubgrade="{"true" if subgrade else "false"}" subgradeName={quoteattr(subgrade)} '
            f'x="{f(x)}" y="{f(y)}" isPartOfBackbone="true" superType="0" superTransitionType="0" '
            f'superNonLinearLength="0.000000000" transitionX="0.000000000" transitionY="0.000000000" '
            f'XByExternalControl="false" YByExternalControl="false" ControlledByParametric="0" '
            f'isTopPoint="{"true" if top else "false"}">{c}</Point>')


def component(name, desc, material, path, verts, pavement):
    v = "".join(f'<Vertex name="{n}" filletTangentLength="0.000000000"/>' for n in verts)
    return (f'<Component name={quoteattr(name)} nameOverride="" description={quoteattr(desc)} '
            f'material={quoteattr(material)} materialPath={quoteattr(path)} isClosed="true" isVoid="false" '
            f'voidType="None" excludeFromTopBottomMesh="false" type="Normal" superTransitionType="0" '
            f'useSuperNonLinearLength="false" superIsAuxiliary="false">{v}'
            f'<ClassificationProperties mainClassification="None" isCourse="true" '
            f'isPavement="{"true" if pavement else "false"}" isSurfaceGrade="false" isCurb="false" '
            f'groupIndex="0"/></Component>')


def top_points(kind):
    """[(name, offset ft, elevation ft relative to the profile grade)] left to right, and the pivot name."""
    sec = SECTION[kind]
    (sl, sr), (ll, lr) = sec["shoulders"], sec["lanes"]
    if kind == "CR45":
        z = lambda off: -SLOPE * abs(off)                          # noqa: E731
        pivot = "CL"
    else:
        z = lambda off: -SLOPE * (off - ll)                        # noqa: E731
        pivot = "EOP_L"
    pts = [("EOS_L", sl), ("EOP_L", ll), ("CL", 0.0), ("EOP_R", lr), ("EOS_R", sr)]
    return [(n, o, z(o)) for n, o in pts], pivot


def template(kind):
    tops, pivot = top_points(kind)
    names = [n for n, _, _ in tops]
    i0 = names.index(pivot)
    xml_pts = []
    for i, (n, off, z) in enumerate(tops):
        style = STYLE[n.split("_")[0]]
        side = "_L" if off < 0 or (off == 0 and i < i0) else "_R"
        if i == i0:
            cons = [("None", 0.0, None, None), ("None", 0.0, None, None)]
        else:
            j = i + 1 if i < i0 else i - 1                     # parent: neighbour toward the pivot
            pn, poff, pz = tops[j]
            part = LABEL[n.split("_")[0]]
            tag = "" if n == "CL" else side
            dx, dz = off - poff, z - pz
            cons = [("Horizontal", dx * FT, pn, f"{part} {'Offset' if n == 'CL' else 'Width'}{tag}"),
                    ("Slope", dz / dx, pn, f"{part} Slope{tag}")]
        xml_pts.append(point(n, style, off * FT, z * FT, cons))
        y = z
        for k, depth in DEPTH.items():                        # layer bottoms straight below the top point
            parent = n if k == "1" else f"{n}{int(k) - 1}"
            y -= depth
            xml_pts.append(point(f"{n}{k}", f"{style} {k}", off * FT, y * FT,
                                 [("Horizontal", 0.0, parent, None),
                                  ("Vertical", -depth * FT, parent, f"Layer {k} Depth")],
                                 top=False, subgrade="Subgrade" if k == "2" else ""))
    ring = lambda a, b: [f"{n}{a}" for n in names] + [f"{n}{b}" for n in reversed(names)]   # noqa: E731
    comps = [component("TC_Asph Conc Wearing Cse", "Asphalt pavement, 10 in.", "TC_Asph Conc Wearing Cse",
                       "Mesh\\Asphalt\\", ring("", "1"), True),
             component("TC_Aggregate Typ A", "Subbase course, 12 in.", "TC_Aggregate Typ A",
                       "Mesh\\Aggregate\\", ring("1", "2"), False)]
    name = NAMES[kind]
    oid = "{" + str(uuid.uuid5(NS, name)).upper() + "}"
    return (f'<Template name={quoteattr(name)} dragPoint="" description={quoteattr(DESC[kind])} '
            f'oid="{oid}" translationDX="0.000000000" translationDY="0.000000000" lastRevisedDate="" '
            f'lastRevisedBy="" revisedInIRD="false" propertiesLink="False"><Points>{"".join(xml_pts)}</Points>'
            f'<Components>{"".join(comps)}</Components></Template>')


def main():
    import xml.etree.ElementTree as ET
    out = {}
    for kind in ("SR917", "RAMP", "CR45"):
        x = template(kind)
        ET.fromstring(x)                                     # well formed
        out[NAMES[kind]] = {"kind": kind, "xml": x, "top": top_points(kind)[0]}
    p = ROOT / "ord" / "json" / "templates.json"
    p.write_text(json.dumps(out, indent=1))
    for n, d in out.items():
        print(n, [(t[0], t[1], round(t[2], 3)) for t in d["top"]], len(d["xml"]), "chars")


if __name__ == "__main__":
    main()
