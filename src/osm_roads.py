"""Road centerlines around the site from OpenStreetMap (traced by its contributors from aerial imagery).

Used only as the tracing source for the design alignments in geometry.py; the alignments themselves are
fitted tangents, curves and spirals, and the names in the plans are fictional.
OpenStreetMap data (c) OpenStreetMap contributors, ODbL 1.0.

Usage: python src/osm_roads.py   (writes data/osm/roads.json in state-plane feet)
"""
from __future__ import annotations

import json
import pathlib
import urllib.request
import xml.etree.ElementTree as ET

from pyproj import Transformer

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = json.loads((ROOT / "data" / "site.json").read_text())
KEEP = {"motorway", "motorway_link", "trunk", "trunk_link", "primary", "secondary", "tertiary",
        "unclassified", "residential", "service"}


def main():
    lo0, la0, lo1, la1 = SITE["osm_bbox_lonlat"]
    url = f"https://api.openstreetmap.org/api/0.6/map?bbox={lo0},{la0},{lo1},{la1}"
    req = urllib.request.Request(url, headers={"User-Agent": "portfolio-alignment-tracing/1.0"})
    root = ET.fromstring(urllib.request.urlopen(req, timeout=120).read())
    tr = Transformer.from_crs(4326, SITE["epsg"], always_xy=True)
    nodes = {}
    for n in root.findall("node"):
        x, y = tr.transform(float(n.get("lon")), float(n.get("lat")))
        nodes[n.get("id")] = (round(x, 2), round(y, 2))
    ways = []
    for w in root.findall("way"):
        t = {x.get("k"): x.get("v") for x in w.findall("tag")}
        if t.get("highway") not in KEEP:
            continue
        pts = [nodes[r.get("ref")] for r in w.findall("nd") if r.get("ref") in nodes]
        ways.append({"id": w.get("id"), "tags": t, "pts": pts, "nodes": [r.get("ref") for r in w.findall("nd")]})
    out = ROOT / "data" / "osm"
    out.mkdir(parents=True, exist_ok=True)
    (out / "roads.json").write_text(json.dumps({"epsg": SITE["epsg"], "license": "ODbL 1.0, (c) OpenStreetMap contributors",
                                                "source": url, "ways": ways}, indent=0))
    print(len(ways), "ways")


if __name__ == "__main__":
    main()
