"""Check the pay items read back from the OpenRoads lighting model (items_lighting.csv, written by
ord/py/report_model.py) against the design: element by element against the quantity ledger, and in total
(summed by item, LF rounded up to 5 ft as in calcs/quantities.py) against calcs/out/quantities.csv.
Writes calcs/out/item_type_check.json; exits 1 on any difference."""
import csv
import json
import math
import pathlib
import sys
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "calcs"))
import quantities as Q  # noqa: E402


def main(path):
    rows = list(csv.DictReader(open(path, newline="")))
    model = defaultdict(lambda: defaultdict(float))
    desc = {}
    for r in rows:
        model[r["AssetId"]][r["PayItem"]] += float(r["Quantity"])
        desc[r["PayItem"]] = (r["Description"], r["Unit"])
    led = {e["id"]: e["items"] for e in Q.ledger()}
    problems = []
    for eid in sorted(set(led) | set(model)):
        a, b = led.get(eid, {}), model.get(eid, {})
        if eid not in model:
            problems.append(f"{eid}: in the ledger, not in the model")
            continue
        if eid not in led:
            problems.append(f"{eid}: in the model, not in the ledger")
            continue
        for item in sorted(set(a) | set(b)):
            if abs(a.get(item, 0.0) - b.get(item, 0.0)) > 1e-3:
                problems.append(f"{eid} {item}: ledger {a.get(item, 0):.3f}, model {b.get(item, 0):.3f}")
    for item, (d, u) in desc.items():
        if (d, u) != Q.ITEMS[item]:
            problems.append(f"{item}: model description/unit {d!r} {u} differ from the catalog")
    tot = defaultdict(float)
    for e in model.values():
        for item, v in e.items():
            tot[item] += v
    want = {r["item"]: r for r in csv.DictReader(open(ROOT / "calcs" / "out" / "quantities.csv", newline=""))}
    table = []
    for item in sorted(set(tot) | set(want)):
        unit = Q.ITEMS[item][1]
        v = tot.get(item, 0.0)
        mq = int(math.ceil(v / 5.0 - 1e-9) * 5) if unit == "LF" else int(round(v))
        cq = int(want[item]["quantity"]) if item in want else None
        ok = cq == mq
        table.append({"item": item, "unit": unit, "model_sum": round(v, 3), "model_quantity": mq,
                      "quantities_csv": cq, "match": ok})
        if not ok:
            problems.append(f"{item}: model {mq} {unit}, quantities.csv {cq}")
    res = {"elements_in_model": len(model), "pay_item_instances": len(rows), "items": table,
           "all_match": not problems, "problems": problems}
    (ROOT / "calcs" / "out" / "item_type_check.json").write_text(json.dumps(res, indent=1))
    for t in table:
        print(f"{t['item']:14s} {t['unit']:5s} model {t['model_quantity']:>7}  quantities.csv {t['quantities_csv']!s:>7}  "
              f"{'match' if t['match'] else 'DIFFERENT'}")
    print(f"{len(model)} tagged elements, {len(rows)} pay item instances, {len(table)} items: "
          + ("all match the ledger and quantities.csv" if not problems else f"{len(problems)} problems"))
    for p in problems[:30]:
        print("  ", p)
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
