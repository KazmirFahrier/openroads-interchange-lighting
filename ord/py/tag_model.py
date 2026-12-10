"""Second pass after build_model.py: attach the pay item and asset Item Types to the elements it listed in
pending_<file>.json (json/job.json "file"), then save."""
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *

FILE = load("job.json")["file"]
log = Log(f"tag_model_{FILE}")
try:
    model = ISessionMgr.ActiveDgnModel
    dgnfile = model.GetDgnFile()
    with open(os.path.join(H, f"pending_{FILE}.json")) as f:
        pend = json.load(f)
    pay = ItemTypeLibrary.FindByName("NYSDOT_PayItems", dgnfile)
    ast = ItemTypeLibrary.FindByName("Lighting_Assets", dgnfile)
    asset_it = ast.GetItemTypeByName("Asset") if ast is not None else None
    n_items = n_assets = bad = 0
    for p in pend:
        try:
            eeh = EditElementHandle(p["eid"], model)
            host = CustomItemHost(eeh, False)
            for k, (item, desc, unit, qty) in enumerate(p["items"]):
                inst = host.ApplyCustomItem(pay.GetItemTypeByName(f"PayItem{k + 1}"))
                inst.SetValue("PayItem", ECValue(item))
                inst.SetValue("Description", ECValue(desc))
                inst.SetValue("Unit", ECValue(unit))
                inst.SetValue("Quantity", ECValue(float(qty)))
                inst.WriteChanges()
                n_items += 1
            if asset_it is not None and p["props"]:
                inst = host.ApplyCustomItem(asset_it)
                for kk, v in p["props"].items():
                    inst.SetValue(kk, ECValue(str(v)))
                inst.WriteChanges()
                n_assets += 1
        except Exception:
            bad += 1
            if bad < 5:
                log(p["id"], traceback.format_exc())
    log("elements", len(pend), "pay item instances", n_items, "asset instances", n_assets, "failed", bad)
    dgnfile.ProcessChanges(DgnSaveReason.eUserInitiated)
    log("saved")
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
