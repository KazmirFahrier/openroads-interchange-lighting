"""3D model elements from json/model.json into the active 3D design file (run with the target file open).

Argument file (json/job.json "file"): "lighting" (proposed lighting and ITS, SR917_CR45_Lighting.dgn) or
"existing" (existing drainage, overhead line, bridge decks, fiber pull box, SR917_CR45_ExUtilities.dgn).

Removes the graphic elements a previous run left, creates the levels and the Item Type libraries
(NYSDOT_PayItems: PayItem1..PayItemN, one per pay item an element carries; Lighting_Assets: Asset), sets the
GCS (NAD83 / New York West ftUS, EPSG 2262) if the file has none, builds every element (a cell when it has more
than one solid) and writes pending_<file>.json (element id -> pay items and asset properties) for
tag_model.py, which attaches the Item Types in a second run (tagging in the run that creates the library hangs).
"""
import math
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *

JOB = load("job.json")
FILE = JOB["file"]
log = Log(f"build_model_{FILE}")
PAY_PROPS = (("PayItem", "s"), ("Description", "s"), ("Unit", "s"), ("Quantity", "d"))
ASSET_PROPS = ("AssetId", "AssetType", "Description", "Alignment", "Station", "Offset", "Circuit", "From", "To",
               "Length", "Fill", "MountingHeight", "PoleLength", "Node", "Deck")


def make_levels(dgnfile, levels):
    flc = dgnfile.GetLevelCache()
    ids = {}
    for name, (color, weight, desc) in levels.items():
        lh = flc.GetLevelByName(name)
        lh = flc.CreateLevel(name, LEVEL_NULL_CODE, LEVEL_NULL_ID) if not lh.IsValid() else EditLevelHandle(lh)
        for fn, args in (("SetByLevelColor", (LevelDefinitionColor(color, dgnfile),)),
                         ("SetByLevelWeight", (weight,)), ("SetDescription", (desc,))):
            try:
                getattr(lh, fn)(*args)
            except Exception as e:
                log("level", name, fn, e)
        ids[name] = lh.GetLevelId()
    flc.Write()
    return ids


def make_item_types(dgnfile, n_pay):
    lib = ItemTypeLibrary.FindByName("NYSDOT_PayItems", dgnfile)
    if lib is None:
        lib = ItemTypeLibrary("NYSDOT_PayItems", dgnfile, False)
        for k in range(1, n_pay + 1):
            it = lib.AddItemType(f"PayItem{k}", False)
            for pname, t in PAY_PROPS:
                p = it.AddProperty(pname, False)
                p.SetType(CustomProperty.Type1.eDouble if t == "d" else CustomProperty.Type1.eString)
        log("pay item library write", lib.Write())
    lib2 = ItemTypeLibrary.FindByName("Lighting_Assets", dgnfile)
    if lib2 is None:
        lib2 = ItemTypeLibrary("Lighting_Assets", dgnfile, False)
        it = lib2.AddItemType("Asset", False)
        for pname in ASSET_PROPS:
            it.AddProperty(pname, False).SetType(CustomProperty.Type1.eString)
        log("asset library write", lib2.Write())


class B:
    def __init__(self, model, levels):
        self.m = model
        mi = model.GetModelInfo()
        self.k = mi.GetUorPerMeter() * FT
        self.go = mi.GetGlobalOrigin()
        self.lv = levels
        log("uor per ft", round(self.k, 4), "global origin", self.go.x, self.go.y, self.go.z)

    def P(self, p):
        return DPoint3d(self.go.x + p[0] * self.k, self.go.y + p[1] * self.k, self.go.z + p[2] * self.k)

    def V(self, v):
        return DVec3d(v[0], v[1], v[2])

    def solid(self, sp):
        eeh = EditElementHandle()
        st = DraftingElementSchema.ToElement(eeh, sp, None, self.m)
        return eeh if st == BentleyStatus.eSUCCESS else None

    def prims(self, d):
        t, k = d["t"], self.k
        if t == "cone":
            return [self.solid(ISolidPrimitive.CreateDgnCone(
                DgnConeDetail(self.P(d["a"]), self.P(d["b"]), d["ra"] * k, d["rb"] * k, True)))]
        if t == "box":
            (x, y, z), (L, W, H), (ux, uy) = d["c"], d["size"], d["u"]
            det = DgnBoxDetail.InitFromCenters(self.P((x, y, z)), self.P((x, y, z + H)), DVec3d(ux, uy, 0),
                                               DVec3d(-uy, ux, 0), L * k, W * k, L * k, W * k, True)
            return [self.solid(ISolidPrimitive.CreateDgnBox(det))]
        if t == "torus":
            det = DgnTorusPipeDetail(self.P(d["c"]), self.V(d["vx"]), self.V(d["vy"]), d["R"] * k, d["r"] * k,
                                     math.radians(d["sweep"]), True)
            return [self.solid(ISolidPrimitive.CreateDgnTorusPipe(det))]
        if t == "sphere":
            return [self.solid(ISolidPrimitive.CreateDgnSphere(DgnSphereDetail(self.P(d["c"]), d["r"] * k)))]
        if t == "prism":
            pts = [self.P((x, y, d["z0"])) for x, y in d["poly"]]
            cv = CurveVector.CreateLinear(pts, CurveVector.eBOUNDARY_TYPE_Outer)
            det = DgnExtrusionDetail(cv, DVec3d(0, 0, (d["z1"] - d["z0"]) * k), True)
            return [self.solid(ISolidPrimitive.CreateDgnExtrusion(det))]
        if t == "pipe":
            out = []
            for a, b in zip(d["p"], d["p"][1:]):
                if math.dist(a, b) > 1e-4:
                    out.append(self.solid(ISolidPrimitive.CreateDgnCone(
                        DgnConeDetail(self.P(a), self.P(b), d["r"] * k, d["r"] * k, True))))
            return out
        if t == "lstr":
            eeh = EditElementHandle()
            LineStringHandler.CreateLineStringElement(eeh, None, [self.P(p) for p in d["p"]], True, self.m)
            return [eeh]
        raise ValueError(t)

    def symb(self, eeh, level):
        ps = ElementPropertiesSetter()
        ps.SetLevel(self.lv[level])
        ps.SetColor(0xFFFFFFFF)       # by level
        ps.SetWeight(0xFFFFFFFF)
        ps.SetLinestyle(0x7FFFFFFF, None)
        ps.Apply(eeh)

    def element(self, e):
        parts = [x for d in e["prims"] for x in self.prims(d)]
        if any(x is None for x in parts):
            raise RuntimeError(f"{e['id']}: a primitive failed")
        if len(parts) == 1:
            eeh = parts[0]
        else:
            eeh = EditElementHandle()
            d0 = e["prims"][0]
            org = self.P(d0.get("a") or d0.get("c") or (d0["p"][0] if "p" in d0 else (*d0["poly"][0], d0["z0"])))
            NormalCellHeaderHandler.CreateCellElement(eeh, e["id"], org, RotMatrix(), True, self.m)
            for ch in parts:
                NormalCellHeaderHandler.AddChildElement(eeh, ch)
            NormalCellHeaderHandler.AddChildComplete(eeh)
        self.symb(eeh, e["level"])
        return eeh


try:
    data = load("model.json")
    els = data["files"][FILE]
    model = ISessionMgr.ActiveDgnModel
    dgnfile = model.GetDgnFile()
    log("file", dgnfile.GetFileName(), "model", model.GetModelName(), "3d", model.Is3d(), "elements", len(els))
    old = [ref.GetElementId() for ref in model.GetGraphicElements()]
    for eid in old:
        eh = EditElementHandle(eid, model)
        if eh.IsValid():
            eh.DeleteFromModel()
    log("removed old elements", len(old))
    if DgnGCS.FromModel(model, True) is None:
        base = BaseGCS()
        base.InitFromEPSGCode(2262)
        g = DgnGCS.CreateGCS(base, model)
        log("GCS EPSG 2262", None if g is None else g.ToModel(model, True, True, False, True))
    levels = make_levels(dgnfile, {k: v for k, v in data["levels"].items()
                                   if any(e["level"] == k for e in els)})
    n_pay = max([len(e["items"]) for e in els] + [0])
    if n_pay:
        make_item_types(dgnfile, n_pay)
    b = B(model, levels)
    pending, bad = [], 0
    for e in els:
        try:
            eeh = b.element(e)
            eeh.AddToModel()
            pending.append({"eid": eeh.GetElementId(), "id": e["id"], "items": e["items"], "props": e["props"]})
        except Exception:
            bad += 1
            if bad < 5:
                log("element", e["id"], traceback.format_exc())
    with open(os.path.join(H, f"pending_{FILE}.json"), "w") as f:
        json.dump(pending, f)
    log("added", len(pending), "failed", bad, "pay item types", n_pay)
    dgnfile.ProcessChanges(DgnSaveReason.eUserInitiated)
    log("saved")
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
