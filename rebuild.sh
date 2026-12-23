#!/bin/sh
# Host side of the pipeline, offline: from the saved pole layout (calcs/out/layout_final.json), the saved web
# responses in data/ and the OpenRoads outputs in ord/logs to the OpenRoads input JSON, the LandXML and the design
# report. The saved layout is tested first: every zone on both grids and every pole against every placement rule.
# Afterwards `git status` should show no changes on the machine that made the committed files; the README lists what can
# differ on another one.
set -e
PY=${PY:-venv/bin/python}
echo "== calcs/layout.py --recheck"; $PY calcs/layout.py --recheck
for s in calcs/warrants.py calcs/verify_lux.py calcs/network.py calcs/clash.py calcs/quantities.py \
         calcs/price.py calcs/item_catalog.py src/landxml.py ord/templates.py ord/export_ord.py \
         ord/plan_json.py ord/sheets_json.py; do
  echo "== $s"; $PY "$s"
done
echo "== host checks of the OpenRoads model"
$PY ord/check_corridor_host.py ord/logs/corridor_dump.json.gz
$PY ord/compare_items.py ord/logs/items_lighting.csv
$PY calcs/report.py
