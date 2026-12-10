"""Pay item report of the active lighting model.

1. Stores a report definition in the file (Reports > NYSDOT > Lighting and ITS Pay Items) over the
   PayItem1..PayItemN Item Types, sorted by pay item, so the quantities can be listed and exported in ORD.
2. Reads every element's pay item instances (and its AssetId) and writes items_<file>.csv for the host,
   which totals them and compares them with calcs/out/quantities.csv and the quantity ledger."""
import csv
import sys
sys.path.insert(0, r"C:\Users\Public\ORD\py")
from _common import *

FILE = load("job.json")["file"]
log = Log(f"report_model_{FILE}")
PROPS = ["PayItem", "Description", "Unit", "Quantity"]


def ecstr(v):
    try:
        return str(v.GetString())
    except Exception:
        return ""


def make_report(dgnfile, lib, classes):
    path = "NYSDOT\\Lighting and ITS Pay Items"
    try:
        if ReportDefinitionNode.FindByPath(path, dgnfile):
            log("report definition already in the file")
            return
    except Exception:
        pass
    schema = lib.GetInternalName()
    cat = ReportCategoryNode("NYSDOT", -1, dgnfile)
    rep = ReportDefinitionNode(cat.CreateReportDefinition("Lighting and ITS Pay Items", -1, False))
    rep.SetScope(ReportScope())
    hsa = DgnECHostSpecificationArray()
    for c in classes:
        hs = DgnECHostSpecification()
        arr = SchemaNameClassNamePairArray()
        arr.append(SchemaNameClassNamePair(schema, c))
        hs.SetPrimaryClasses(arr)
        hsa.append(hs)
    rep.SetHostSpecifications(hsa)
    grp = ColumnGroupNode(rep.GetColumnGroupNode(True))
    for p in PROPS:
        col = ColumnDefinitionNode(grp.CreateColumnDefinition(p, -1))
        acc = ReportColumnAccessorArray()
        for c in classes:
            acc.append(ReportColumnAccessor(QualifiedECAccessor(schema, c, p)))
        col.SetAccessors(acc)
        col.Write()
    srt = SortingGroupNode(rep.GetSortingGroupNode(True))
    srt.CreateSortingRule("PayItem", -1).Write()
    log("report definition write", rep.Write(), cat.Write())


try:
    model = ISessionMgr.ActiveDgnModel
    dgnfile = model.GetDgnFile()
    lib = ItemTypeLibrary.FindByName("NYSDOT_PayItems", dgnfile)
    classes = []
    k = 1
    while lib.GetItemTypeByName(f"PayItem{k}") is not None:
        classes.append(f"PayItem{k}")
        k += 1
    try:
        make_report(dgnfile, lib, classes)
    except Exception:
        log("report definition failed", traceback.format_exc())
    rows = []
    for ref in model.GetGraphicElements():
        eeh = EditElementHandle(ref.GetElementId(), model)
        host = CustomItemHost(eeh, False)
        a = host.GetCustomItem("Lighting_Assets", "Asset")
        aid = ""
        if a is not None:
            v = ECValue()
            a.GetValue(v, "AssetId")
            aid = ecstr(v)
        for c in classes:
            inst = host.GetCustomItem("NYSDOT_PayItems", c)
            if inst is None:
                continue
            vals = []
            for p in PROPS:
                v = ECValue()
                inst.GetValue(v, p)
                vals.append(v.GetDouble() if p == "Quantity" else ecstr(v))
            rows.append([ref.GetElementId(), aid, c] + vals)
    out = os.path.join(H, f"items_{FILE}.csv")
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ElementId", "AssetId", "ItemType"] + PROPS)
        w.writerows(rows)
    log("pay item instances", len(rows), "on", len(set(r[0] for r in rows)), "elements ->", out)
    dgnfile.ProcessChanges(DgnSaveReason.eUserInitiated)
except Exception:
    log("ERROR", traceback.format_exc())
log.end()
