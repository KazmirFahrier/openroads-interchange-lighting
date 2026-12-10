"""Alignments with stationing and profiles (json/geometry.json), in SR917_CR45_Geometry.dgn.

Each alignment is a chain of tangents and circular curves (from the traced and fitted centerlines), named and
given an ORD alignment feature definition; stationing starts at 0+00 at its start, as in the calculations.
The profile is rebuilt from the VPIs: tangents and symmetric parabolic curves of the given lengths. Every
alignment's length and its profile at 50 stations are checked against the design values."""
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *
from build_geometry_math import prof

log = Log("build_geometry")


def vp(s, z):
    return DPoint3d(s * FT, z * FT, 0.0)


try:
    d = load("geometry.json")
    con, gm = geometric_model()
    fds = [str(x) for x in FeatureDefinitionManager.GetFeatureDefinitions(con, "Alignment")]
    log("alignment feature definitions:", len(fds))
    worst = 0.0
    for a in d["alignments"]:
        els = []
        for e in a["elements"]:
            if e["type"] == "line":
                els.append(IBcLinearLine.Create1(P(*e["start"]), P(*e["end"])))
            else:
                rot = RotationDirection.eCounterClockwise if e["rot"] == "ccw" else RotationDirection.eClockwise
                els.append(IBcLinearCircle.CreateByCenterStartPointEndPointRotationDirection(
                    P(*e["center"]), P(*e["start"]), P(*e["end"]), rot))
        cplx = IBcLinearComplex.Create3(els, True, 0.003)
        fd = "Alignment\\Road\\" + a["feature"]
        al = gm.CreateAlignmentByLinearElement(cplx, a["name"], fd, a["name"], True)
        if al is None:
            log(a["name"], "FAILED to create the alignment"); continue
        al.SetFeatureDefinition(fd, a["name"])   # the name parameters above do not name it; this does
        L = al.GetLinearGeometry().GetLength2d() / FT
        st = al.AddStationing(0.0, 0.0, False)
        # profile: tangents and parabolas between the VPIs
        v, vc = a["vpis"], a["vcurves"]
        parts, cur = [], v[0]
        for j in range(1, len(v) - 1):
            Lc = vc[j - 1]
            g0 = (v[j][1] - v[j - 1][1]) / (v[j][0] - v[j - 1][0])
            g1 = (v[j + 1][1] - v[j][1]) / (v[j + 1][0] - v[j][0])
            if Lc > 0:
                bvc = (v[j][0] - Lc / 2, v[j][1] - g0 * Lc / 2)
                if bvc[0] - cur[0] > 1e-4:
                    parts.append(IBcVLinearLine.Create1(vp(*cur), vp(*bvc)))
                parts.append(IBcVLinearParabola.Create4(vp(*v[j]), DPoint3d(1.0, g0, 0.0), DPoint3d(1.0, g1, 0.0), Lc * FT))
                cur = (v[j][0] + Lc / 2, v[j][1] + g1 * Lc / 2)
            else:
                parts.append(IBcVLinearLine.Create1(vp(*cur), vp(*v[j])))
                cur = v[j]
        parts.append(IBcVLinearLine.Create1(vp(*cur), vp(*v[-1])))
        vcx = IBcVLinearComplex.Create2(parts)
        pr = al.CreateProfileByProfileElement(vcx, True, True)
        dz = []
        g = pr.GetVLinearGeometry() if pr is not None else None
        if g is not None:
            for k in range(51):
                s = a["length"] * k / 50
                try:
                    r = g.GetElevationAtProjectedDist(s * FT, 1e-6)
                    z = [x for x in (r if isinstance(r, tuple) else (r,)) if isinstance(x, float)][-1] / FT
                    dz.append(abs(z - prof(v, vc, s)))
                except Exception as e:
                    dz.append(None); log("  elevation ERR", e); break
        ok = [x for x in dz if x is not None]
        worst = max([worst] + ok)
        log(f"{a['name']}: {fd} length {L:.3f} ft (design {a['length']:.3f}), stationing {st is not None}, "
            f"profile {pr is not None} from {len(parts)} pieces, max profile difference "
            f"{max(ok) if ok else 'n/a'} ft over {len(ok)} stations")
    names = [x.GetName().GetWCharCP() for x in gm.GetAlignments() if x.IsFinalElement()]
    log("alignments in the file:", names, "| worst profile difference", round(worst, 4), "ft")
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
