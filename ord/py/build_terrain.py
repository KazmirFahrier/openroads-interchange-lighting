"""Existing ground terrain model from the LiDAR points (json/terrain.json), in SR917_CR45_Terrain.dgn.

Points go into a Bentley DTM (metres, as the civil API expects), the project boundary is added as the hull, the
DTM is triangulated and becomes a civil TerrainSurface named EG with an Existing terrain feature definition."""
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *

log = Log("build_terrain")
try:
    import MSPyTerrainModel as T
    d = load("terrain.json")
    con, gm = geometric_model()
    for s in list(gm.GetTerrainSurfaces()):
        log("terrain already in the file:", s.GetName().GetWCharCP() if s.GetName() else "?")
    dtm = T.BcDTM.Create()
    pts = [DPoint3d(x * FT, y * FT, z * FT) for x, y, z in d["points"]]
    log("add points", len(pts), dtm.AddPoints(pts))
    hull = [DPoint3d(x * FT, y * FT, z * FT) for x, y, z in d["hull"]]
    if hull[0].Distance(hull[-1]) > 1e-6:
        hull.append(hull[0])
    st = dtm.AddLinearFeature(T.DTMFeatureType.Hull, hull, len(hull), 1)
    log("hull", len(hull), st)
    log("triangulation parameters before", dtm.GetTriangulationParameters())
    log("triangulate", dtm.Triangulate())
    log("points", dtm.GetPointCount(), "triangles", dtm.GetTrianglesCount(), "range", dtm.GetRange())
    ts = gm.CreateTerrainSurface(dtm)
    log("terrain surface", ts is not None)
    # The full path is needed. The second argument should name the surface EG, but it comes out as EG1:
    # fix_terrain_name.py renames it.
    fd = r"Terrain\Existing\Existing Contours and Triangles"
    log("feature definition", fd, ts.SetFeatureDefinition(fd, "EG"))
    for s in gm.GetTerrainSurfaces():
        r = s.GetDTM().GetRange()
        log("terrain", s.GetName().GetWCharCP() if s.GetName() else "?", "feature", s.GetFeatureName().GetWCharCP(),
            "definition", s.GetFeatureDefinition(), "range", r)
    ISessionMgr.GetActiveDgnFile().ProcessChanges(DgnSaveReason.UserInitiated) if hasattr(ISessionMgr.GetActiveDgnFile(), "ProcessChanges") else None
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
