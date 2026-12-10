"""Check every pay item in calcs/out/quantities.csv against the NYSDOT Pay Item Catalog.

Looks up each item number (US Customary) and compares the unit, then writes the catalog
description next to the plan description in calcs/out/item_catalog_check.md. Responses are
cached in data/item_catalog/ so the check can be rerun offline.

Run:  python3 calcs/item_catalog.py
"""
from __future__ import annotations

import csv
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "item_catalog"
OUT = ROOT / "calcs" / "out"
API = "https://pic.dot.ny.gov/pic-api/RefItems/uscustomary"


def lookup(item: str):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{item}.json"
    if f.exists():
        data = json.loads(f.read_text())
    else:
        q = urllib.parse.urlencode({"itemNumber": item, "suffix": "", "specType": "", "specStatus": "",
                                    "keywords": "", "dnumber": "", "startDate": "", "endDate": ""})
        req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "portfolio-estimate/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read().decode())
        f.write_text(json.dumps(data, indent=1))
        time.sleep(0.5)
    recs = data if isinstance(data, list) else [data]
    return next((r for r in recs if isinstance(r, dict) and r.get("item") == item), None)


def main():
    rows = list(csv.DictReader(open(OUT / "quantities.csv")))
    md = ["# Pay item check against the NYSDOT Pay Item Catalog\n",
          "Each item number on sheet 03 looked up in the NYSDOT Pay Item Catalog (US Customary). "
          "The plan description is shortened or clarified for the sheet; the unit must match.\n",
          "| Item | Unit (plan / catalog) | Catalog description | Catalog status | Plan description |",
          "|---|---|---|---|---|"]
    bad = []
    for r in rows:
        c = lookup(r["item"])
        if not c:
            bad.append(f"{r['item']}: not found in the catalog")
            md.append(f"| {r['item']} | {r['unit']} / - | NOT FOUND | - | {r['description']} |")
            continue
        unit = (c.get("iunits") or "").strip()
        status = (c.get("status") or "").strip() + (" (obsolete)" if c.get("iobselet") == "Y" else "")
        ok = unit.upper() == r["unit"].upper()
        if not ok:
            bad.append(f"{r['item']}: unit {r['unit']} on the plans, {unit} in the catalog")
        if c.get("iobselet") == "Y":
            bad.append(f"{r['item']}: obsolete in the catalog")
        md.append(f"| {r['item']} | {r['unit']} / {unit}{'' if ok else ' (MISMATCH)'} | {c.get('idescr', '').strip()} | "
                  f"{status} | {r['description']} |")
    md += ["", f"{len(rows)} items checked, {len(bad)} problems." + ("" if not bad else " " + "; ".join(bad) + ".")]
    (OUT / "item_catalog_check.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
