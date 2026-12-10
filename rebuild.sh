#!/bin/sh
# Host side of the pipeline, offline: from the saved pole layout (calcs/out/layout_final.json), the saved web
# responses in data/ and the OpenRoads outputs in ord/logs to the OpenRoads input JSON, the LandXML and the design
# report. Afterwards `git status` should show no changes.
set -e
PY=${PY:-venv/bin/python}
for s in calcs/warrants.py calcs/verify_lux.py calcs/network.py calcs/clash.py calcs/quantities.py \
         calcs/price.py calcs/item_catalog.py src/landxml.py ord/templates.py ord/export_ord.py \
         ord/plan_json.py ord/sheets_json.py; do
  echo "== $s"; $PY "$s"
done
echo "== host checks of the OpenRoads model"
$PY ord/check_corridor_host.py ord/logs/corridor_dump.json.gz
$PY ord/compare_items.py ord/logs/items_lighting.csv
$PY calcs/report.py
