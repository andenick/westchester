# Westchester Sidewalk Coverage v5.3 - Downloads

## Files

| File | Format | Size | Use case |
|------|--------|------|----------|
| `westchester-sidewalks-v5.3.geojson.gz` | GeoJSON (gzipped) | 14.4 MB | Maximum compatibility (browser, QGIS, ArcGIS) |
| `westchester-sidewalks-v5.3.fgb` | FlatGeobuf | 29.0 MB | Spatial-indexed binary; supports range queries over HTTP |
| `westchester-sidewalks-v5.3.parquet` | GeoParquet (zstd) | 11.1 MB | Analytics - load with `geopandas.read_parquet()` or DuckDB-spatial |

## Schema

See `manifest.json` for the full attribute dictionary.

## License

ODbL (Open Data Commons Open Database License), matching the upstream OpenStreetMap
road network. You may freely use, modify, and redistribute this data as long as
you (a) attribute the source and (b) keep derivative datasets under ODbL.

## Provenance

Derived from `westchester_sidewalk_v5.3.geojson` (60,626 features) via the buffer-inferred v5.3 methodology
(seg20_buf35, 35% threshold). See the methodology page for the full pipeline.

## Citation

> Westchester Sidewalk Coverage v5.3 (2025). Derived from OSM road network and
> project-internal sidewalk geometry. Methodology: buffer-inferred coverage at
> 20-meter segment length, 35-meter buffer, 35% threshold. Aggregate: 22.8% of
> road-miles have sidewalk on >=1 side. Available under ODbL.

## Refresh cadence

OSM road network: monthly. Sidewalk source layer: episodic. Full export rebuild: annual.
