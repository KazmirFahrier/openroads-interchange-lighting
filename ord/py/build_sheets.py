"""The 11 plan sheets in SR917_CR45_Sheets.dgn from json/sheets.json (run with that file open, after build_plan.py).

Each sheet is a sheet model (ANSI D, 34 x 22 in., printed at 1:1) with its border, title block, notes, labels,
tables and details drawn in sheet inches. Plan views are references to the 2D models of SR917_CR45_Lighting.dgn:
placed so the window's center lands on the viewport's center, scaled 1 in. = 50 ft (1 in. = 250 ft for the title
sheet's overview), rotated by the window's rotation and clipped to the viewport. Each reference is checked by
mapping a model point through the attachment's transform; the log gives the error in sheet inches.

Sheet models with the same names are deleted and made again on every run.
"""
import math
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *

log = Log("build_sheets")
INCH = 0.0254
JUST = {"MIDDLE_CENTER": "eCenterMiddle", "MIDDLE_LEFT": "eLeftMiddle", "LEFT": "eLeftBaseline", "MIDDLE_RIGHT": "eRightMiddle"}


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


def sheet_model(dgnfile, n, name):
    old = find_model(dgnfile, name)
    if old is not None:
        log("deleted old", name, dgnfile.DeleteModel(old))
    m = dgnfile.CreateNewModel(MsPyDgnModelStatus(), name, DgnModelType.eSheet, False, None)
    if m is None:
        raise RuntimeError("could not create " + name)
    mi = m.GetModelInfo()
    u = UnitDefinition.GetStandardUnit(StandardUnit.eEnglishInches)
    mi.SetWorkingUnits(u, u)
    k = mi.GetUorPerMeter() * INCH
    go = mi.GetGlobalOrigin()
    sd = mi.GetSheetDef()
    sd.Enable(True)
    sd.SetUnits(u)
    sd.SetSize(34.0 * k, 22.0 * k)               # storage units (UORs); 34 x 22 in. = ANSI D at 1:1
    sd.SetOrigin(DPoint2d(go.x, go.y))
    sd.SetFormName("ANSI D")
    sd.SetPltFileName("pdf.pltcfg")
    sd.SetPlotScaleFactor(1.0)
    sd.SetSheetNumber(n)
    sd.SetSheetName(name[3:])
    m.SetModelInfo(mi)
    m.SaveModelSettings()
    return m


class Draw:
    def __init__(self, m, levels, lvdata, styles, font):
        self.m, self.lv, self.lvdata, self.styles, self.font = m, levels, lvdata, styles, font
        mi = m.GetModelInfo()
        self.k = mi.GetUorPerMeter() * INCH
        self.go = mi.GetGlobalOrigin()
        self.samples = []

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
        elif t in ("circle", "arc"):
            r = e["r"] * self.k
            a0, sw = (0.0, 2 * math.pi) if t == "circle" else (math.radians(e["a0"]), math.radians((e["a1"] - e["a0"]) % 360))
            ArcHandler.CreateArcElement(eeh, None, self.P(e["c"]), r, r, 0.0, a0, sw, False, self.m)
        elif t == "text":
            return self.text(e)
        else:
            return None
        self.symb(eeh, e["lv"])
        return eeh

    def text(self, e):
        h = e["h"] * self.k
        rp = RunProperties.Create(self.font, DPoint2d(h * 0.85, h), self.m)
        pp = ParagraphProperties.Create(self.m)
        pp.SetJustification(getattr(TextElementJustification, JUST.get(e.get("j"), "eLeftMiddle")))
        tb = TextBlock(TextBlockProperties.Create(self.m), pp, rp, self.m)
        tb.AppendText(e["s"])
        if e.get("rot"):
            tb.SetOrientation(RotMatrix.FromAxisAndRotationAngle(2, math.radians(e["rot"])))
        tb.SetUserOrigin(self.P(e["p"]))
        tb.PerformLayout()
        if len(self.samples) < 6 and not e.get("rot") and len(e["s"]) >= 12:
            r = tb.GetNominalRange()
            w_in = (r.high.x - r.low.x) / self.k
            self.samples.append((e["s"][:30], e["h"], len(e["s"]), round(w_in / (e["h"] * len(e["s"])), 3),
                                 round((r.high.y - r.low.y) / self.k / e["h"], 3)))
        eeh = EditElementHandle()
        r = TextHandlerBase.CreateElement(eeh, None, tb)
        if r != TextBlockToElementResult.eTEXTBLOCK_TO_ELEMENT_RESULT_Success:
            log("text failed", e["s"][:40], r)
            return None
        self.symb(eeh, e["lv"])
        return eeh


def attach(model, r, d, pinfo):
    """Reference r["model"] of the plan file: model point r["ref"] (ft) on sheet point r["at"] (in.), 1 in. =
    r["scale"] ft, rotated so the window's bearing r["rot"] reads left to right, clipped to r["clip"] (in.)."""
    mon = DgnDocumentMoniker.CreateFromFileName(r["file"])
    st, att = model.CreateDgnAttachment(mon, r["model"], True)
    if att is None:
        log("attach failed", r["model"], st)
        return None
    pm = pinfo["models"][r["model"]]
    kf, (gx, gy, gz) = pm["uor_per_ft"], pm["go"]
    k, go = d.k, d.go
    att.SetMasterOrigin(DPoint3d(go.x + r["at"][0] * k, go.y + r["at"][1] * k, 0.0))
    att.SetRefOrigin(DPoint3d(gx + r["ref"][0] * kf, gy + r["ref"][1] * kf, 0.0))
    a = math.radians(r["rot"])
    probe = (r["ref"][0] + 100.0 * math.cos(a) - 40.0 * math.sin(a), r["ref"][1] + 100.0 * math.sin(a) + 40.0 * math.cos(a))
    want = (r["at"][0] + 100.0 / r["scale"], r["at"][1] + 40.0 / r["scale"])

    def err(scale_div, sign):
        att.SetStoredScale(1.0 / scale_div)
        att.SetRotMatrix(RotMatrix.FromAxisAndRotationAngle(2, sign * a))
        t = Transform()
        att.GetTransformToParent(t, True)
        p = DPoint3d(gx + probe[0] * kf, gy + probe[1] * kf, 0.0)
        t.Multiply(p)
        return math.hypot((p.x - go.x) / k - want[0], (p.y - go.y) / k - want[1])

    tries = [(r["scale"] * 12.0, -1), (r["scale"] * 12.0, 1), (r["scale"], -1), (r["scale"], 1),
             (r["scale"] * kf / k, -1), (r["scale"] * kf / k, 1)]
    errs = [(err(sd_, sg), sd_, sg) for sd_, sg in tries]
    e0, sd_, sg = min(errs)
    e_final = err(sd_, sg)
    try:
        att.SetRotateClipping(False)
    except Exception:
        pass
    hw, hh = r["clip"][0] / 2 * k, r["clip"][1] / 2 * k
    st_c = att.SetClipPoints([DPoint2d(-hw, -hh), DPoint2d(hw, -hh), DPoint2d(hw, hh), DPoint2d(-hw, hh), DPoint2d(-hw, -hh)])
    try:
        att.SetNestDepth(1)
    except Exception:
        pass
    st_w = att.WriteToModel()
    log("  ref", r["model"], f"1:{sd_:g}", "rot sign", sg, f"probe error {e_final:.4f} in.",
        "(others " + ", ".join(f"{e:.3f}" for e, _, _ in errs) + ")", "clip", st_c, "write", st_w)
    return e_final


try:
    data = load("sheets.json")
    pinfo = load("plan_info.json")
    m0 = ISessionMgr.ActiveDgnModel
    dgnfile = m0.GetDgnFile()
    log("file", dgnfile.GetFileName(), "active", m0.GetModelName(), "named boundaries", pinfo["named_boundaries"])
    xs = find_model(dgnfile, "XS Stacked")
    if xs is not None and len(list(xs.GetGraphicElements())) == 0:
        log("deleted empty seed model XS Stacked", dgnfile.DeleteModel(xs))
    levels = make_levels(dgnfile, data["levels"])
    styles = make_linestyles(dgnfile, data["linestyles"], 1.0)
    font = DgnFontManager.GetDefaultTrueTypeFont()
    try:
        f = DgnFontManager.FindSystemFont("Arial")
        if f is not None:
            font = f
    except Exception as e:
        log("font", e)
    log("levels", len(levels), "styles", styles, "font", font.GetName() if hasattr(font, "GetName") else font)
    worst = 0.0
    for sh in data["sheets"]:
        try:
            m = sheet_model(dgnfile, sh["n"], sh["name"])
            d = Draw(m, levels, data["levels"], styles, font)
            n = bad = 0
            for e in sh["elements"]:
                try:
                    if e["t"] == "text" and not pinfo["named_boundaries"]:
                        e = dict(e, s=e["s"].replace('named boundary "', 'window "'))
                    eeh = d.element(e)
                    if eeh is None or eeh.AddToModel() != BentleyStatus.eSUCCESS:
                        bad += 1
                        continue
                    n += 1
                except Exception:
                    bad += 1
                    if bad < 4:
                        log(sh["name"], traceback.format_exc())
            log(sh["name"], "elements", n, "failed", bad, "uor per in.", round(d.k, 4), "global origin", d.go.x, d.go.y)
            if d.samples:
                log("  text width / (h x chars), height / h:", d.samples)
            for r in sh["refs"]:
                try:
                    e_ = attach(m, r, d, pinfo)
                    worst = max(worst, e_ if e_ is not None else 99.0)
                except Exception:
                    log("  attach", traceback.format_exc())
                    worst = 99.0
        except Exception:
            log(sh["name"], traceback.format_exc())
    log("worst reference probe error, in.", round(worst, 4))
    dgnfile.ProcessChanges(DgnSaveReason.eUserInitiated)
    log("saved")
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
