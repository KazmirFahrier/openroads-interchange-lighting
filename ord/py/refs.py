"""Attach references to the active model: json/refs.json [[file name in the dgn folder, model name], ...]
(skips ones already attached), live nesting depth 1, and save."""
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *
log = Log("refs")
DGN = r"C:\Users\a\Documents\ORD-Interchange\dgn"
try:
    mref = ISessionMgr.ActiveDgnModelRef
    have = [(str(a.GetAttachFileName()).lower(), str(a.GetAttachModelName())) for a in (mref.GetDgnAttachments() or [])]
    for fn, mdl in load("refs.json"):
        if any(fn.lower() in h[0] and h[1] == mdl for h in have):
            log("already", fn, mdl); continue
        mon = DgnDocumentMoniker.CreateFromFileName(os.path.join(DGN, fn))
        st, att = mref.CreateDgnAttachment(mon, mdl, True)
        if att is None:
            log("attach failed", fn, mdl, st); continue
        att.SetIsDisplayed(True)
        att.SetNestDepth(1)
        log("attach", fn, mdl, st, att.WriteToModel())
    for a in mref.GetDgnAttachments():
        log("ref", a.GetAttachFileName(), a.GetAttachModelName(), "missing", a.IsMissingFile(), a.IsMissingModel())
    ISessionMgr.ActiveDgnModel.GetDgnFile().ProcessChanges(DgnSaveReason.eUserInitiated)
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
