"""Shared start for the OpenRoads build scripts (python load <script> inside OpenRoads Designer 2026).

Import order follows ORD's CivilPyLib template (ECObjects before MstnPlatform); a failed import leaves the
interpreter unusable until ORD restarts. Each script logs to C:\\Users\\Public\\ORD\\<name>.log and ends the log
with a line starting END so the driver on the host knows it finished."""
import json
import os
import sys
import time
import traceback

from MSPyBentley import *
from MSPyBentleyGeom import *
from MSPyECObjects import *
from MSPyMstnPlatform import *
from MSPyDgnPlatform import *
from MSPyTerrainModel import *
from CivilPyLinearGeometry import *
from CivilPySDK import *

H = r"C:\Users\Public\ORD"
JSON = os.path.join(H, "json")
FT = 1200.0 / 3937.0            # US survey foot in metres (the civil API works in metres)


class Log:
    def __init__(self, name):
        self.path = os.path.join(H, name + ".log")
        self.lines = []
        self.t0 = time.time()

    def __call__(self, *a):
        self.lines.append(" ".join(str(x) for x in a))
        for _ in range(50):
            try:
                with open(self.path, "w", encoding="utf-8") as f:
                    f.write("\n".join(self.lines) + "\n")
                return
            except OSError:
                time.sleep(0.1)

    def end(self):
        self(f"END {time.time() - self.t0:.1f} s")


def load(name):
    with open(os.path.join(JSON, name), encoding="utf-8") as f:
        return json.load(f)


def geometric_model():
    con = ConsensusConnection.GetActive()
    host = GeometryModelHost(con)
    gm = host.GetActiveGeometricModel() or host.GetOrCreateGeometricModel()
    return con, gm


def P(x, y, z=0.0):
    """Point in metres from US survey feet."""
    return DPoint3d(x * FT, y * FT, z * FT)
