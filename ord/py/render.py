"""Render shaded views of the active model (with its references) to PNG files in C:\\Users\\Public\\ORD\\img.

json/views.json: [{"name", "center": [x, y, z] ft, "height": ft (view height), "az": deg (direction from the
target toward the eye, counterclockwise from east), "el": deg above horizontal, "px": image height in pixels,
"depth": ft (front to back clip, default 3 x height), "mode": "smooth" | "wire" | "hidden" | "constant",
"hide": [parts of reference file names to switch off for this view]}].
The view keeps the window's aspect ratio (MicroStation widens a frustum to the window), so the image is
rendered at that aspect and cropped on the host."""
import math
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *
log = Log("render")
MODES = {"smooth": MSRenderMode.eSmoothShade, "wire": MSRenderMode.eWireframe, "hidden": MSRenderMode.eHiddenLine,
         "constant": MSRenderMode.eConstantShade}
try:
    out_dir = os.path.join(H, "img")
    os.makedirs(out_dir, exist_ok=True)
    mref = ISessionMgr.ActiveDgnModelRef
    model = ISessionMgr.ActiveDgnModel
    mi = model.GetModelInfo()
    k = mi.GetUorPerMeter() * FT
    go = mi.GetGlobalOrigin()
    vp = IViewManager.GetActiveViewSet().GetViewport(0)
    d0 = vp.GetViewDelta()
    aspect = d0.x / d0.y
    log("window aspect", round(aspect, 4))
    atts = list(mref.GetDgnAttachments() or [])
    for v in load("views.json"):
        hidden = []
        for a in atts:
            if any(h.lower() in str(a.GetAttachFileName()).lower() for h in v.get("hide", [])):
                a.SetIsDisplayed(False)
                hidden.append(a)
        az, el = math.radians(v["az"]), math.radians(v["el"])
        ez = (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))      # toward the eye
        ex = (-math.sin(az), math.cos(az), 0.0)                                             # screen right
        ey = (ez[1] * ex[2] - ez[2] * ex[1], ez[2] * ex[0] - ez[0] * ex[2], ez[0] * ex[1] - ez[1] * ex[0])
        Hh = v["height"] * k
        W = Hh * aspect
        D = v.get("depth", 3 * v["height"]) * k
        c = [go.x + v["center"][0] * k, go.y + v["center"][1] * k, go.z + v["center"][2] * k]
        pts = []
        for zf in (-0.5, 0.5):                  # rear, then front
            for yf in (-0.5, 0.5):
                for xf in (-0.5, 0.5):
                    a_, b_, c_ = xf * W, yf * Hh, zf * D
                    pts.append(DPoint3d(*[c[i] + a_ * ex[i] + b_ * ey[i] + c_ * ez[i] for i in range(3)]))
        st = vp.SetupFromFrustum(pts)
        sy = vp.SynchWithViewInfo(False, False)
        dl = vp.GetViewDelta()
        size = Point2d()
        size.y = int(v["px"])
        size.x = int(round(v["px"] * dl.x / dl.y))
        fn = os.path.join(out_dir, v["name"] + ".png")
        if os.path.exists(fn):
            os.remove(fn)
        r = MstnImage.saveView(fn, size, MODES[v.get("mode", "smooth")], ImageFileFormat.eIMAGEFILE_PNG, False, True, 0)
        log(v["name"], "frustum", st, "synch", sy, "delta ft", round(dl.x / k, 2), round(dl.y / k, 2), round(dl.z / k, 2),
            "image", size.x, size.y, "save", r, os.path.exists(fn) and os.path.getsize(fn), "hidden", len(hidden))
        for a in hidden:
            a.SetIsDisplayed(True)
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
