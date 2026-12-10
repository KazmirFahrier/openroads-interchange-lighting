"""Dump every corridor's template drops and its 3D top features (vertices in US ft) to
corridor_check.json, for the host to compare with the design cross sections (Align.z_at)."""
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *

log = Log("check_corridor")
w = lambda x: x.GetWCharCP() if hasattr(x, "GetWCharCP") else str(x)
out = {}
try:
    con, gm = geometric_model()
    for c in gm.GetCorridors():
        nm = w(c.GetName())
        drops = [(td.GetStartStation() / FT, td.GetStopStation() / FT, td.GetInterval() / FT, w(td.GetTemplate().GetName()) if td.GetTemplate() else "none")
                 for td in c.GetTemplateDrops()]
        res = w(c.GetTemplateDropResults())
        feats = []
        for le in c.GetLinearEntity3ds():
            g = le.GetGeometry()
            pts = []
            prims = list(g) if hasattr(g, "__iter__") else [g]
            for p in prims:
                try:
                    t = p.GetCurvePrimitiveType()
                    if t == ICurvePrimitive.eCURVE_PRIMITIVE_TYPE_LineString:
                        pts += [(q.x / FT, q.y / FT, q.z / FT) for q in p.GetLineString()]
                    else:
                        for i in range(21):
                            q = p.FractionToPoint(i / 20.0)
                            pts.append((q.x / FT, q.y / FT, q.z / FT))
                except Exception as e:
                    log(nm, w(le.GetName()), "geometry", type(p).__name__, e)
            feats.append({"name": w(le.GetName()), "feature": w(le.GetFeatureName()), "top": le.GetIsTop(), "pts": pts})
        out[nm] = {"drops": drops, "results": res, "features": feats}
        log(nm, "drops", drops, "features", len(feats), "points", sum(len(f["pts"]) for f in feats),
            "results", res[:200].replace("\n", " | "))
    with open(os.path.join(H, "corridor_check.json"), "w") as f:
        json.dump(out, f)
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
