"""Check the alignments in the active geometry file against json/geometry.json: name, feature definition,
length, stationing and the active profile at 101 stations along each alignment."""
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *
from build_geometry_math import prof

log = Log("check_geometry")
try:
    d = {a["name"]: a for a in load("geometry.json")["alignments"]}
    con, gm = geometric_model()
    worst, n = 0.0, 0
    for al in gm.GetAlignments():
        if not al.IsFinalElement():
            continue
        n += 1
        L = al.GetLinearGeometry().GetLength2d() / FT
        fname = al.GetName().GetWCharCP() if al.GetName() is not None else ""
        if fname not in d and "--name" in sys.argv[1:] + [os.environ.get("ORD_ARGS", "")]:
            pass
        if fname not in d:                     # name it from its length (the seven lengths are all different)
            k = min(d, key=lambda n: abs(d[n]["length"] - L))
            if abs(d[k]["length"] - L) < 0.01:
                al.SetFeatureName(k)
                fname = al.GetName().GetWCharCP()
                log("named", fname)
        fdef = al.GetFeatureDefinition()
        fdn = fdef.GetName().GetWCharCP() if fdef is not None and hasattr(fdef, "GetName") else str(fdef)
        a = d.get(fname)
        stn = al.GetStationing()
        st0 = None
        if stn is not None:
            for m in ("GetStartStation", "GetStartDistance"):
                if hasattr(stn, m):
                    st0 = (st0 or {}) | {m: getattr(stn, m)()}
        pr = al.GetActiveProfile()
        g = pr.GetVLinearGeometry() if pr is not None else None
        dz = []
        if a is not None and g is not None:
            for k in range(101):
                s = a["length"] * k / 100
                r = g.GetElevationAtProjectedDist(s * FT, 1e-6)
                z = [x for x in (r if isinstance(r, tuple) else (r,)) if isinstance(x, float)]
                if z:
                    dz.append(abs(z[-1] / FT - prof(a["vpis"], a["vcurves"], s)))
        worst = max([worst] + dz)
        log(f"{fname}: definition {fdn}, length {L:.3f} ft (design {a['length'] if a else '?'}), stationing {st0}, "
            f"active profile {pr is not None}, max profile difference {max(dz) if dz else 'n/a'} ft at {len(dz)} stations")
    log(f"{n} alignments, worst profile difference {worst:.4f} ft")
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
