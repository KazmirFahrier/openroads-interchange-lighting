# Existing ground (DEM)

`existing_ground.npz` is the existing-ground grid used by every calculation and by the OpenRoads terrain model.

- Source: USGS 3DEP 1 m bare-earth DEM. At this site the 1 m tiles come from the lidar project
  NY_3County_2019_A19 (tiles USGS_1M_17_x67y474, x68y473 and x68y474, published 2021-11-17), listed by the USGS
  National Map products API for the site's bounding box.
- Access: the USGS 3DEPElevation ImageServer `exportImage` call (`src/dem.py`), which resamples (bilinear) the
  1 m data into the requested grid: NAD83 / New York West (ftUS), EPSG 2262, 3 ft cells over the box in
  `data/site.json`, elevations NAVD88, converted from metres to US survey feet.
- `raw/export.tif` (not in the repository) is the GeoTIFF the server returned; `python src/dem.py` fetches it again.

The terrain and the traced road geometry come from a real diamond interchange (`data/site.json`); the route names,
traffic volumes, utilities and drainage of the project are fictional or assumed.
