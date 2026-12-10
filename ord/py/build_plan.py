"""2D plan models in SR917_CR45_Lighting.dgn from json/plan.json (run with that file open):

  "Lighting Plan"      roadway edges, baselines and station ticks, bridges, existing utilities, the lighting and
                       ITS work, and the outline of each plan sheet's window
  "Existing Contours"  2 ft contours of the LiDAR ground

and one named boundary per plan sheet window (drawing scale 1 in. = 50 ft, view rotated so the window reads left
to right). The API has no way to create a named boundary group, so the boundaries are ungrouped.

Both models are deleted and drawn again on every run. Writes plan_info.json (storage units and global origin of
the plan models, named boundaries made) for build_sheets.py.
"""
import math
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *

log = Log("build_plan")
RATIO = 600.0                    # 1 in. = 50 ft


def make_levels(dgnfile, levels):
    flc = dgnfile.GetLevelCache()
    ids = {}
    for name, (color, weight, style, desc) in levels.items():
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


def make_linestyles(dgnfile, styles, per_inch):
    """Custom dash patterns, given in plotted inches, stored in master units (per_inch master units per plotted
    inch). Returns {name: line style number}."""
    nums = {}
    for name, strokes in styles.items():
        try:
            mp = LineStyleManager.GetLineStyleMap(dgnfile)
            if mp is None or mp.GetLineStyleEntry(name) is None:
                lc = LsComponent.CreateLineCodeComponent(name)
                for dash, length in strokes:
                    lc.AppendStroke(LsStrokeData.Create(dash, length * per_inch))
                st1 = lc.AddToDgn(dgnfile)
                ls = LineStyleHandle.Create(name)
                ls.SetUnitsType(LsUnit.eMaster)
                ls.SetComponent(lc)
                log("line style", name, st1, ls.AddToDgn(dgnfile))
            nums[name] = LineStyleManager.GetNumberFromName(name, dgnfile, True)
        except Exception:
            log("line style", name, traceback.format_exc())
    return nums


def find_model(dgnfile, name):
    for mi_ in dgnfile.GetModelIndex():
        if not mi_.IsDeleted() and mi_.GetName() == name:
            return dgnfile.LoadModelById(mi_.GetModelId())
    return None


def new_plan_model(dgnfile, name, seed):
    old = find_model(dgnfile, name)
    if old is not None:
        log("deleted old", name, dgnfile.DeleteModel(old))
    m = dgnfile.CreateNewModel(MsPyDgnModelStatus(), name, DgnModelType.eNormal, False, seed)
    if m is None:
        raise RuntimeError("could not create model " + name)
    mi = m.GetModelInfo()
    ft = UnitDefinition.GetStandardUnit(StandardUnit.eEnglishSurveyFeet)
    inch = UnitDefinition.GetStandardUnit(StandardUnit.eEnglishSurveyInches)
    log("units", name, mi.SetWorkingUnits(ft, inch))
    m.SetModelInfo(mi)
    m.SaveModelSettings()
    return m


class Draw:
    def __init__(self, m, levels, lvdata, styles):
        self.m, self.lv, self.lvdata, self.styles = m, levels, lvdata, styles
        mi = m.GetModelInfo()
        self.k = mi.GetUorPerMeter() * FT
        self.go = mi.GetGlobalOrigin()

    def P(self, q):
        return DPoint3d(self.go.x + q[0] * self.k, self.go.y + q[1] * self.k, 0.0)

    def symb(self, eeh, lv):
        ps = ElementPropertiesSetter()
        ps.SetLevel(self.lv[lv])
        ps.SetColor(0xFFFFFFFF)
        ps.SetWeight(0xFFFFFFFF)
        st = self.lvdata[lv][2]
        ps.SetLinestyle(self.styles.get(st, 0) if isinstance(st, str) else st, None)
        ps.Apply(eeh)

    def element(self, e):
        eeh = EditElementHandle()
        t = e["t"]
        if t == "line":
            a, b = e["p"]
            LineHandler.CreateLineElement(eeh, None, DSegment3d(self.P(a), self.P(b)), False, self.m)
        elif t == "lstr":
            LineStringHandler.CreateLineStringElement(eeh, None, [self.P(q) for q in e["p"]], False, self.m)
        elif t == "shape":
            pts = [self.P(q) for q in e["p"]]
            ShapeHandler.CreateShapeElement(eeh, None, pts + [pts[0]], False, self.m)
        elif t == "circle":
            r = e["r"] * self.k
            ArcHandler.CreateArcElement(eeh, None, self.P(e["c"]), r, r, 0.0, 0.0, 2 * math.pi, False, self.m)
        else:
            return None
        self.symb(eeh, e["lv"])
        return eeh


try:
    plan = load("plan.json")
    m3 = ISessionMgr.ActiveDgnModel
    dgnfile = m3.GetDgnFile()
    log("file", dgnfile.GetFileName(), "active", m3.GetModelName())
    levels = make_levels(dgnfile, plan["levels"])
    styles = make_linestyles(dgnfile, plan["linestyles"], plan["scale"])
    log("levels", len(levels), "styles", styles)
    info = {"models": {}, "named_boundaries": []}
    boundaries = {}
    for name, key in (("Existing Contours", "contours"), ("Lighting Plan", "elements")):
        m = new_plan_model(dgnfile, name, m3)
        d = Draw(m, levels, plan["levels"], styles)
        n = bad = 0
        for e in plan[key]:
            try:
                eeh = d.element(e)
                if eeh is None or eeh.AddToModel() != BentleyStatus.eSUCCESS:
                    bad += 1
                    continue
                n += 1
                if (e.get("tag") or "").startswith("NB:"):
                    boundaries[e["tag"][3:]] = eeh
            except Exception:
                bad += 1
                if bad < 4:
                    log(name, traceback.format_exc())
        info["models"][name] = {"uor_per_ft": d.k, "go": [d.go.x, d.go.y, d.go.z], "elements": n, "failed": bad}
        log(name, "elements", n, "failed", bad, "uor per ft", round(d.k, 4), "global origin", d.go.x, d.go.y)
        if key == "elements":
            plan_model = m
    for w in plan["windows"] + [plan["strip"]]:
        try:
            eeh = boundaries.get(w["name"])
            if eeh is None:
                log("no boundary shape for", w["name"])
                continue
            nb = NamedBoundary.Create()
            st_g = nb.SetGraphicalElement(eeh)
            nb.SetName(WString(w["name"]))
            nb.SetDescription(WString(f"Plan sheet window, 1 in. = 50 ft, rotated {w['rot']:.4f} deg"))
            nb.SetModelRef(plan_model)
            nb.SetDrawingScale(RATIO)
            st_v = nb.SetViewOrientation(RotMatrix.FromAxisAndRotationAngle(2, math.radians(-w["rot"])))
            st_s = nb.Save()
            log("named boundary", w["name"], "element", st_g, "view", st_v, "save", st_s)
            if st_s == 0:
                info["named_boundaries"].append(w["name"])
        except Exception:
            log("named boundary", w["name"], traceback.format_exc())
    found = []
    for i in range(20):
        try:
            b = NamedBoundary.FindByIndex(i, plan_model)
        except Exception:
            b = None
        if b is None:
            break
        found.append(str(b.GetName()))
    log("named boundaries in the plan model", found)
    with open(os.path.join(JSON, "plan_info.json"), "w") as f:
        json.dump(info, f)
    dgnfile.ProcessChanges(DgnSaveReason.eUserInitiated)
    log("saved")
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
