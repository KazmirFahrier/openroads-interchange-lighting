"""Build the plan set PDF from the 11 sheets printed one by one in OpenRoads Designer (pdf/sheets/): merge them in
order, add a bookmark per sheet and the document properties, and optionally render small previews.

usage: merge_pdfs.py [preview dir]"""
import sys, json, pathlib
import pymupdf as fitz
root = pathlib.Path(__file__).resolve().parent.parent
names = [s["name"] for s in json.loads((root / "ord" / "json" / "sheets.json").read_text())["sheets"]]
src = sorted((root / "pdf" / "sheets").glob("[0-9][0-9]_*.pdf"))
assert len(src) == len(names), f"{len(src)} sheet PDFs, expected {len(names)}"
out = fitz.open()
for f, n in zip(src, names):
    assert f.name == n.replace(" ", "_") + ".pdf", (f.name, n)
    d = fitz.open(f)
    assert d.page_count == 1 and round(d[0].rect.width / 72, 2) == 34 and round(d[0].rect.height / 72, 2) == 22, f
    out.insert_pdf(d)
out.set_toc([[1, n, i + 1] for i, n in enumerate(names)])
out.set_metadata({"title": "SR 917 / CR 45 Interchange - Highway Lighting and CCTV (portfolio plan set)",
                  "author": "K. Fahrier", "subject": "Portfolio project - not for construction",
                  "keywords": "OpenRoads Designer, interchange lighting, IES RP-8, NYSDOT",
                  "creator": "OpenRoads Designer 2026 (26.00.01.118), sheet by sheet"})
target = root / "pdf" / "SR917_CR45_Plan_Set.pdf"
out.save(target, garbage=3, deflate=True)
print(target.relative_to(root), out.page_count, "pages", target.stat().st_size, "bytes")
prev = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
if prev:
    prev.mkdir(parents=True, exist_ok=True)
    for i, p in enumerate(out):
        p.get_pixmap(dpi=45).save(prev / f"p{i+1:02d}.png")
        print(i + 1, p.rect.width / 72, "x", p.rect.height / 72, "in.", len(p.get_drawings()), "paths", len(p.get_text()), "chars")
