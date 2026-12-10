"""Price calcs/out/quantities.csv from NYSDOT bid history (Pay Item Catalog bid-history API).

For each item: statewide quantity-weighted average of the low (rank 1) bids let between
START and END, the same basis as NYSDOT's Weighted Average Item Price Report, after dropping
low bids whose unit price is outside 0.2 to 5 times the median low bid (keying errors and
one-off items). Raw responses are cached in data/bid_history/ so the estimate can be rebuilt
offline. Unit prices are rounded to cents and amounts to whole dollars before they are added.

Run:  python3 calcs/price.py
"""
from __future__ import annotations

import csv
import json
import statistics
import time
import urllib.parse
import urllib.request
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "bid_history"
OUT = ROOT / "calcs" / "out"
START, END = "12/01/2023", "12/10/2026"
API = "https://pic.dot.ny.gov/pic-api/RefItems/PICUSCustomaryBidHistory"
OUTLIER = (0.2, 5.0)      # keep low bids within these multiples of the median unit price
THIN = 2                  # items priced from this many contracts or fewer are listed in the notes
MOBILIZATION = 0.04       # 699.040001 Mobilization, as a percentage of the items
CONTINGENCY = 0.10        # of items plus mobilization
# Items whose bid history in the window is too thin to price; unit price and reason shown in the estimate.
OVERRIDES = {
    "670.15114510": (7065.00, "no low bids since 2018 for the Type S davit light standard; priced at the 2023-2026 "
                     "low bid for the next size up in the same family, 670.15134510 Type R (36 to 42 1/2 ft pole, "
                     "14 3/4 ft davit), one contract, so conservative"),
    "683.03010010": (14810.27, "no low bids since 2018 for the CCTV field equipment site; priced at the weighted low "
                     "bid for 680.84430210 CCTV 334 cabinet (3 contracts, 2023-2026), which carries the same field "
                     "equipment (cabinet, switch, media converter, surge protection)"),
}
# Items with no low bids in the window: priced from a wider window (start date), same method.
WIDE = {"670.01111302": "01/01/2018", "683.04104011": "01/01/2018"}
# Lump sums priced as a share of the other items: none. Work zone traffic control (619) is outside this
# project's scope (project plan); the contract's 619 items would carry it.
ALLOWANCES = {}


def money(s) -> float:
    return float(str(s).replace("$", "").replace(",", "")) if s not in (None, "", "NA") else 0.0


def dollars(x) -> int:
    return int(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def cents(x) -> float:
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def fetch(item: str, start: str = START):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / (f"{item}.json" if start == START else f"{item}_from_{start[-4:]}.json")
    if f.exists():
        return json.loads(f.read_text())
    q = urllib.parse.urlencode({"itemNumber": item, "startDate": start, "endDate": END})
    req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "portfolio-estimate/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read().decode())
    if not isinstance(data, list):
        raise RuntimeError(f"{item}: unexpected response {str(data)[:200]}")
    f.write_text(json.dumps(data, indent=1))
    time.sleep(0.5)
    return data


def weighted(data):
    """Quantity-weighted low-bid unit price after the outlier screen.
    Returns (price, quantity, contracts, bids used, bids dropped)."""
    recs = []
    for region in data or []:
        for rec in region.get("records", []):
            if rec.get("bidRank") not in (1, "1"):
                continue
            q = float(rec.get("btoqty") or 0)
            if q <= 0:
                continue
            recs.append((q, money(rec.get("btxtamt")), rec.get("contid")))
    if not recs:
        return None, 0.0, 0, 0, 0
    med = statistics.median(a / q for q, a, _ in recs)
    keep = [r for r in recs if OUTLIER[0] * med <= r[1] / r[0] <= OUTLIER[1] * med]
    qty = sum(q for q, _, _ in keep)
    ext = sum(a for _, a, _ in keep)
    return ext / qty, qty, len({c for _, _, c in keep}), len(keep), len(recs) - len(keep)


def main():
    rows = list(csv.DictReader(open(OUT / "quantities.csv")))
    lines, notes, missing = [], [], []
    priced = {}
    for r in rows:
        item = r["item"]
        if item in ALLOWANCES:
            continue
        price, q, ncon, used, dropped = weighted(fetch(item))
        basis = f"{ncon}"
        if item in WIDE and price is None:
            price, q, ncon, used, dropped = weighted(fetch(item, WIDE[item]))
            basis = f"{ncon}*"
            notes.append(f"{item}: no low bids in the window; weighted average of {used} low bids "
                         f"{WIDE[item][-4:]} to {END[-4:]}.")
        if item in OVERRIDES:
            price, why = OVERRIDES[item]
            basis = "see note"
            notes.append(f"{item}: {why}.")
        elif ncon and ncon <= THIN:
            notes.append(f"{item}: priced from {ncon} contract{'s' if ncon > 1 else ''} only.")
        if dropped:
            notes.append(f"{item}: {dropped} low bid{'s' if dropped > 1 else ''} outside {OUTLIER[0]} to "
                         f"{OUTLIER[1]:.0f} times the median unit price dropped.")
        if price is None:
            missing.append(item)
        priced[item] = (cents(price) if price else 0.0, basis)
    items_total = sum(dollars(priced[r["item"]][0] * float(r["quantity"])) for r in rows if r["item"] in priced)
    for item, (share, why) in ALLOWANCES.items():
        priced[item] = (float(dollars(items_total * share)), "allowance")
        notes.append(f"{item}: {why}.")
    total = 0
    for r in rows:
        price, basis = priced[r["item"]]
        qty = float(r["quantity"])
        amt = dollars(price * qty)
        total += amt
        lines.append([r["item"], r["description"], r["unit"], r["quantity"],
                      f"{price:,.2f}" if price else "no bids", f"{amt:,}", basis])
    mob = dollars(total * MOBILIZATION)
    cont = dollars((total + mob) * CONTINGENCY)
    grand = total + mob + cont
    with open(OUT / "estimate.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["item", "description", "unit", "quantity", "unit_price", "amount", "contracts_priced"])
        w.writerows(sorted(lines, key=lambda l: l[0]))
    with open(OUT / "estimate_totals.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["line", "amount"])
        w.writerows([["Subtotal, items", total], [f"699.040001 Mobilization ({MOBILIZATION:.0%} of items)", mob],
                     [f"Contingency ({CONTINGENCY:.0%} of items and mobilization)", cont], ["Total", grand]])
    (OUT / "estimate_notes.json").write_text(json.dumps(notes, indent=1))
    md = ["# Engineer's estimate (preliminary)\n",
          f"Unit prices: statewide quantity-weighted average of low bids, NYSDOT lettings {START} to {END}, "
          "from the NYSDOT Pay Item Catalog bid history, after dropping low bids outside "
          f"{OUTLIER[0]} to {OUTLIER[1]:.0f} times the median unit price. Exceptions are listed in the notes. "
          "Self-directed portfolio project; fictional site. Work zone traffic control (619) is not in this scope.\n",
          "| Item | Description | Unit | Qty | Unit price $ | Amount $ | Contracts |",
          "|---|---|---|---|---|---|---|"]
    md += ["| " + " | ".join(str(x) for x in l) + " |" for l in sorted(lines, key=lambda l: l[0])]
    md += [f"| | **Subtotal, items** | | | | **{total:,}** | |",
           f"| 699.040001 | Mobilization ({MOBILIZATION:.0%} of items) | | | | {mob:,} | |",
           f"| | Contingency ({CONTINGENCY:.0%} of items and mobilization) | | | | {cont:,} | |",
           f"| | **Total** | | | | **{grand:,}** | |", ""]
    if any(str(l[-1]).endswith("*") for l in lines):
        md += ["\\* priced from a wider window, see notes.", ""]
    md.append("Price notes:\n")
    md += [f"- {n}" for n in notes]
    if missing:
        md.append("\nNo bids (priced at 0, need a manual price): " + ", ".join(missing))
    (OUT / "estimate.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
