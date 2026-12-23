# SR 917 / CR 45 Interchange: Highway Lighting and CCTV in OpenRoads Designer

Partial interchange lighting and a CCTV camera for a diamond interchange, designed from the calculations up and
modeled in OpenRoads Designer 2026: terrain, alignments, corridors, a 3D lighting and ITS model whose elements
carry NYSDOT pay items as Item Types, and an 11-sheet plan set printed from OpenRoads sheet models.

The route names are fictional; the terrain is real New York State LiDAR around an existing diamond interchange,
and the existing drainage and utilities are assumed. Portfolio project, not for construction.

![Sheet 05, lighting and ITS plan at the ramp terminals](docs/img/sheet05.png)

## Deliverables

| Deliverable | File |
| --- | --- |
| Plan set, 11 sheets, ANSI D | [`pdf/SR917_CR45_Plan_Set.pdf`](pdf/SR917_CR45_Plan_Set.pdf) (single sheets in `pdf/sheets`) |
| Design report: warrants, illuminance, pole placement, electrical, CCTV, clash check, estimate, model checks | [`docs/design_report.md`](docs/design_report.md) |
| OpenRoads design files (keep the six in one folder; they reference each other by file name) | `ord/dgn/*.dgn` |
| LandXML 1.2: existing ground TIN and the 7 alignments with profiles | `build/landxml/CR45_SR917_Interchange.xml` |
| Quantities and engineer's estimate | `calcs/out/quantities.csv`, `calcs/out/estimate.md` |
| Pay items read back from the OpenRoads Item Types | `ord/logs/items_lighting.csv` |

## Design summary

| | |
| --- | --- |
| Site | SR 917, 4-lane divided expressway, 55 mph, AADT 32,000, on bridges over CR 45 (2 lanes, AADT 9,000); ramps A to D 6,000 / 4,000 / 4,000 / 6,000 |
| Warrant | Partial interchange lighting, AASHTO PIL-1 and PIL-2 met |
| Scope | 4 gores, 2 ramp terminals, CR 45 between them, both underpasses; 1 CCTV camera with fiber to the county pull box; 2 services |
| Lighting | 33 Type S aluminum light standards (davit arm, breakaway base, LED Type III) and 2 LED underdeck luminaires; all 9 zones meet the IES RP-8-22 average and uniformity targets, point by point on 5 ft grids, checked on 1 ft grids |
| Pole placement | Every pole checked in 3D against the LiDAR ground and finished grade: exit gore area, slope ahead of the base, ground fall across the foundation, median, pavement, overhead line, bridge decks |
| Electrical | Two 120/240 V services; 5 lighting circuits at 240 V and a 120 V camera circuit; worst voltage drop 2.93% |
| Conduit | 7,605 ft of 2 in. conduit in trench, 378 ft of 3 in. HDPE in 9 directional bores, 52 pull boxes; 1,654 ft of fiber conduit with 2 handholes |
| Clash check | Against the drainage, the utility poles and the underground power section: 2 clashes with drainage pipes at standard depth, 0 after 2 conduit dips |
| Estimate | 26 NYSDOT pay items priced from NYSDOT bid history; $1,685,811 with mobilization and contingency |

## OpenRoads model

| File | Contents |
| --- | --- |
| `SR917_CR45_Terrain.dgn` | Terrain model EG from the LiDAR points: 72,316 points, 141,373 triangles |
| `SR917_CR45_Geometry.dgn` | 7 alignments with stationing and profiles |
| `SR917_CR45_Corridor.dgn` | 7 corridors from 3 project templates |
| `SR917_CR45_ExUtilities.dgn` | Existing drainage, overhead line, bridge decks and girders, county fiber pull box (assumed) |
| `SR917_CR45_Lighting.dgn` | 3D lighting and ITS model, 290 elements with pay item and asset Item Types (620 pay item instances); 2D plan models "Lighting Plan" and "Existing Contours" with 4 named boundaries |
| `SR917_CR45_Sheets.dgn` | 11 sheet models; the plan sheets reference the plan models, rotated and clipped to the named boundaries |

Each model was checked after it was built (logs in `ord/logs`, summary in section 8 of the design report): the
alignments against the design at 101 stations each, every corridor vertex against the design sections, the Item
Type report against the quantity table item by item, and each sheet reference by mapping a point through its
transform.

![The 3D model over the terrain](ord/renders/overall_iso.png)

| | |
| --- | --- |
| ![A light standard on its breakaway base](ord/renders/pole_L9.png) | ![The SR 917 bridges over CR 45 from below, with the underdeck luminaires](ord/renders/bridges_from_below.png) |

## How it is built

The design is computed in Python on the host, written to JSON, and built in OpenRoads Designer by Python scripts
that run inside it (`python load <script>`). Every number on the sheets and in the report comes from the same
calculation outputs.

1. **Site data** (`src`): road centerlines from OpenStreetMap (`osm_roads.py`), the LiDAR DEM from USGS 3DEP
   (`dem.py`), design alignments and profiles fitted to them (`geometry.py`), the assumed existing drainage
   (`drainage.py`), and the shared site model with typical sections, pavement and gores (`model.py`).
2. **Calculations** (`calcs`): warrants (`warrants.py`); point-by-point illuminance from the manufacturers' IES
   files (`lighting.py`, `ies.py`); the pole layout, solved as a mixed-integer program zone group by zone group
   with the 3D placement rules as constraints (`layout.py`) and checked on 1 ft grids (`verify_lux.py`); the
   conduit network, circuits, voltage drop and conduit fill (`network.py`, `elec.py`); the 3D clash check and
   conduit dips (`clash.py`); quantities, prices and the pay item catalog check (`quantities.py`, `price.py`,
   `item_catalog.py`); and the design report (`report.py`).
3. **Export** (`ord`): `export_ord.py` writes the terrain, geometry and 3D model JSON; `templates.py` the corridor
   templates; `plan_json.py` the 2D plan graphics and sheet windows; `sheets_json.py` the 11 sheet layouts.
   `src/landxml.py` writes the LandXML.
4. **OpenRoads Designer** (`ord/py`, run with the file open, from `C:\Users\Public\ORD\py`, reading
   `C:\Users\Public\ORD\json`):

   | Open file | Scripts |
   | --- | --- |
   | Terrain | `build_terrain.py`, `fix_terrain_name.py` |
   | Geometry | `build_geometry.py`, `check_geometry.py` |
   | Corridor | `build_corridor.py`, `check_corridor.py` (compared on the host by `ord/check_corridor_host.py`) |
   | ExUtilities | `build_model.py` with `json/job.json` set to `{"file": "existing"}` |
   | Lighting | `build_model.py` and `tag_model.py` with `{"file": "lighting"}`, `report_model.py` (compared on the host by `ord/compare_items.py`), `refs.py`, `render.py`, `build_plan.py` |
   | Sheets | `build_sheets.py`, then each sheet model printed to PDF |

   `ord/vmrun.sh` holds the shell helpers that drove OpenRoads in a Windows VM from the host.
5. **Plan set**: `ord/merge_pdfs.py` merges the 11 printed sheets with bookmarks.

## Rebuilding

Host side (Python 3.13), offline:

```bash
python3 -m venv venv && venv/bin/pip install -r requirements.txt
```

```bash
./rebuild.sh && git status --short
```

`rebuild.sh` first tests the saved pole layout (`calcs/out/layout_final.json`) again, every zone and every placement
rule (`calcs/layout.py --recheck`), then runs the calculations through the OpenRoads input JSON, the LandXML, the
host checks of the OpenRoads model and the design report. On the machine that made the committed files `git status`
then shows no changes. On another one the results are the same, but five generated files can differ in ways that do
not matter: rounding in the last digits (`calcs/out/corridor_check.json`, `ord/json/model.json`), a contour point
(`ord/json/plan.json`), and which diagonal splits a square of four ground points in the LandXML surface, with its
triangle count in `ord/json/terrain.json`.

The solve itself (`calcs/layout.py`) is not part of the rebuild: it has time limits, so a new solve on another machine
can return a different layout that also passes every check. After moving a pole by hand in `layout_final.json`, run
`rebuild.sh`: it stops if a zone or a rule fails, and otherwise at the pay item comparison until the OpenRoads scripts
have run on the new JSON and `ord/logs/items_lighting.csv` is saved again.

The scripts that fetch from the web (`src/osm_roads.py`, `src/dem.py`, and `calcs/price.py` and
`calcs/item_catalog.py` for items they have not seen) save what they fetch in `data`.

OpenRoads side: OpenRoads Designer 2026 with Python, the workspace "Imperial (Survey Foot) Standards" and the
workset in `ord/SR917_CR45_Lighting.cfg`. Copy `ord/py` and `ord/json` to `C:\Users\Public\ORD`, then run the
scripts in the order of the table above with the key-in `python load C:\Users\Public\ORD\py\<script>`. Each
script writes `C:\Users\Public\ORD\<name>.log`.

## Repository layout

| Folder | Contents |
| --- | --- |
| `src` | Site data and the shared site model |
| `calcs` | Design calculations; outputs in `calcs/out` |
| `data` | Inputs: site box, alignments, drainage, DEM, OpenStreetMap extract, IES files, bid history and pay item catalog responses |
| `ord` | Export to OpenRoads (`*.py`), the OpenRoads scripts (`py`), their input JSON (`json`), the design files (`dgn`), logs and renders |
| `build` | LandXML and the host-side plots |
| `pdf` | The plan set and the single sheets |
| `docs` | The design report and the README images |

## Sources and credits

- Terrain: USGS 3DEP 1 m DEM, lidar project NY_3County_2019 (public domain); see `data/dem/README.md`.
- Road centerlines: © OpenStreetMap contributors, Open Database License (ODbL); used only to trace the alignments.
- Photometry: Leotek IES files, which remain Leotek's data; see `data/photometry/README.md`.
- Prices and item descriptions: NYSDOT Pay Item Catalog and its bid history.
- Criteria: NYSDOT Highway Design Manual Chapters 10 and 12; ANSI/IES RP-8-22 values as reproduced in the WisDOT
  Traffic Engineering, Operations and Safety Manual 11-4; AASHTO warrants as reproduced in the TxDOT Highway
  Illumination Manual and the NJDOT Design Manual - Roadway 11.3.1; NYSDOT Standard Specifications Sections 206,
  670, 680 and 683; NEC 2023 Chapter 9 tables. NYSDOT standard sheets are referenced by number (sheet 11).

## Limitations

- Portfolio exercise, not for construction. The route names are fictional; the drainage, overhead line, county
  fiber pull box, bridge structure depths and traffic volumes are assumed.
- RP-8 values come from RP-8-22 as reproduced by WisDOT; check them against the current edition before any real use.
- Unit prices are statewide bid averages, not a site-specific estimate; thinly bid items are listed in the report.
- The clash check is the project's own 3D check, not OpenRoads' utility clash detection.
- Not done: a glare check, a comparison with a commercial lighting program, a camera view study, available fault
  current, soil and wind checks, and work zone traffic control plans.
- Points found in review whose fix needs a new issue of the OpenRoads model and the sheets are listed in section 10 of
  the design report.
- Built with a Bentley Education license, which stamps each printed sheet "Academic use only".
