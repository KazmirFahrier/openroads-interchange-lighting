"""Fit view 1 to everything (with references) for a screenshot check."""
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *
log = Log("fitview")
try:
    PyCadInputQueue.SendKeyin("FIT VIEW EXTENDED")
    PyCadInputQueue.SendDataPoint(DPoint3d(0, 0, 0), 1)
    PyCadInputQueue.SendReset()
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
