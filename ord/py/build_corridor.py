"""Corridors for the existing pavement, in SR917_CR45_Corridor.dgn (run with that file open).

References SR917_CR45_Geometry.dgn, creates the three project templates from json/templates.json
(written by ord/templates.py), and builds one corridor per alignment with one template drop over its
full length at a 25 ft interval. Re-running replaces the corridors made before."""
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *

log = Log("build_corridor")
DGN = r"C:\Users\a\Documents\ORD-Interchange\dgn"
INTERVAL_FT = 25.0


def w(x):
    return x.GetWCharCP() if hasattr(x, "GetWCharCP") else str(x)


def kind(name):
    return "SR917" if name.startswith("SR917") else "RAMP" if name.startswith("RAMP") else "CR45"


try:
    mref = ISessionMgr.ActiveDgnModelRef
    log("active file", w(mref.GetDgnFile().GetFileName()))
    atts = mref.GetDgnAttachments()
    have = [w(a.GetAttachFileName()) for a in atts] if atts is not None else []
    log("attachments before", have)
    for fn in ("SR917_CR45_Geometry.dgn",):
        if not any(fn.lower() in h.lower() for h in have):
            mon = DgnDocumentMoniker.CreateFromFileName(os.path.join(DGN, fn))
            ret = mref.CreateDgnAttachment(mon, "", True)
            log("attach", fn, ret[0])
            if ret[0] == BentleyStatus.eSUCCESS:
                a = ret[1]
                a.SetIsDisplayed(True)
                a.SetLocateLock(True)
                a.SetNestDepth(1)
                log("write attachment", a.WriteToModel())

    con, gm = geometric_model()
    refs = list(gm.GetReferencedModels())
    log("referenced geometric models", len(refs))
    als = {}
    for m in refs + [gm]:
        for al in m.GetAlignments():
            if al.IsFinalElement() and al.GetActiveProfile() is not None and w(al.GetName()):
                als[w(al.GetName())] = al
    log("alignments with active profiles", sorted(als))

    old = list(gm.GetCorridors())
    for c in old:
        gm.DeleteEntity(c)
    log("removed old corridors", len(old))

    T = {t["kind"]: (name, t["xml"]) for name, t in load("templates.json").items()}

    for nm in sorted(als):
        al = als[nm]
        corr = al.CreateCorridorByAlignment(nm)
        if corr is None:
            log(nm, "corridor FAILED"); continue
        st = al.GetStationing().GetStartStation()
        L = al.GetLinearGeometry().GetLength2d()
        tname, xml = T[kind(nm)]
        tmpl = Template.CreateFromXMLFragment(con, xml, False)  # XML in metres; one per drop (a drop takes its template over)
        td = corr.AddTemplateDrop(st, st + L, INTERVAL_FT * FT, tmpl, 0.0, 0.0, f"{nm} existing pavement")
        log(nm, "corridor", w(corr.GetName()), "in", w(corr.GetDgnModelP().GetModelName()) if corr.GetDgnModelP() else "?",
            "drop", tname, "ok" if td is not None else "FAILED", f"{st / FT:.2f} to {(st + L) / FT:.2f} ft")
    log("corridors now", [w(c.GetName()) for c in gm.GetCorridors()])
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
