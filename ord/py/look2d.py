"""Fit view 1 on the active 2D model and save a wireframe image (img/look2d.png); log levels in use."""
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *
from collections import Counter
log = Log("look2d")
try:
    m = ISessionMgr.ActiveDgnModel
    flc = m.GetDgnFile().GetLevelCache()
    c = Counter()
    rng = DRange3d()
    first = True
    for ref in m.GetGraphicElements():
        eh = ElementHandle(ref)
        try:
            lid = eh.GetElementRef().GetLevel() if hasattr(eh.GetElementRef(), "GetLevel") else None
        except Exception:
            lid = None
        name = None
        try:
            lh = flc.GetLevel(lid) if lid is not None else None
            name = lh.GetName() if lh is not None and lh.IsValid() else lid
        except Exception:
            name = lid
        c[(str(eh.GetElementType()).split(".")[-1], str(name))] += 1
    log("model", m.GetModelName(), "3d", m.Is3d(), dict(c))
    vp = IViewManager.GetActiveViewSet().GetViewport(0)
    d0 = vp.GetViewDelta()
    log("aspect", d0.x / d0.y)
    k = m.GetModelInfo().GetUorPerMeter() * FT
    cx, cy, w = load("look.json")
    W = w * k; Hh = W * d0.y / d0.x
    pts = []
    for zf in (-0.5, 0.5):
        for yf in (-0.5, 0.5):
            for xf in (-0.5, 0.5):
                pts.append(DPoint3d(cx * k + xf * W, cy * k + yf * Hh, zf * 1e9 if m.Is3d() else 0))
    log("frustum", vp.SetupFromFrustum(pts), vp.SynchWithViewInfo(False, False))
    size = Point2d(); size.x, size.y = 2600, int(2600 * d0.y / d0.x)
    fn = os.path.join(H, "img", "look2d.png")
    if os.path.exists(fn): os.remove(fn)
    log("save", MstnImage.saveView(fn, size, MSRenderMode.eWireframe, ImageFileFormat.eIMAGEFILE_PNG, False, True, 0))
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
