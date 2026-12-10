"""Second step after build_terrain.py (same file open): the terrain comes out of SetFeatureDefinition named EG1;
rename it EG and log its point and triangle counts."""
import sys
sys.path.insert(0, r"C:\\Users\\Public\\ORD\\py")
from _common import *
log = Log("fix_terrain_name")
w = lambda x: x.GetWCharCP() if hasattr(x, "GetWCharCP") else str(x)
try:
    con, gm = geometric_model()
    for ts in gm.GetTerrainSurfaces():
        log("before", w(ts.GetName()), w(ts.GetFeatureName()))
        log("set", w(ts.SetFeatureName("EG")))
    for ts in gm.GetTerrainSurfaces():
        log("after", w(ts.GetName()), w(ts.GetFeatureName()), ts.GetDTM().GetPointCount(), ts.GetDTM().GetTrianglesCount())
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
