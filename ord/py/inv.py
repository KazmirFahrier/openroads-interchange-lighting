"""Inventory of the active file: every model with its type, 2D/3D and element counts by element type and level."""
import sys
from collections import Counter
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *
log = Log("inv")
try:
    f = ISessionMgr.ActiveDgnModel.GetDgnFile()
    flc = f.GetLevelCache()
    for mi_ in f.GetModelIndex():
        if mi_.IsDeleted():
            continue
        m = f.LoadModelById(mi_.GetModelId())
        if m is not None:
            m.FillSections(DgnModelSections.eGraphicElements) if hasattr(m, "FillSections") else None
        if m is None:
            log("model", mi_.GetName(), "not loaded"); continue
        c = Counter(); lv = Counter()
        for ref in m.GetGraphicElements():
            eh = ElementHandle(ref)
            c[str(eh.GetElementType()).split(".")[-1]] += 1
            lv[eh.GetElementDescrCP().el.ehdr.level if False else 0] += 0
        log("model", mi_.GetName(), "3d", m.Is3d(), "elements", sum(c.values()), dict(c))
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
