# Westchester Sidewalk Coverage — Methodology v6

**Version:** v6
**Date:** 2026-05-28
**Supersedes:** v5.3 (2025-11-28)

## Summary

v6 inverts the data hierarchy used in v5.3. Authoritative Westchester County
sidewalk polygons are now the **primary source of truth**, OpenStreetMap (OSM)
standalone `footway=sidewalk` geometry **supplements** where the authoritative
layer is silent, and the per-side buffer is used only as an **adjacency test**
(does a sidewalk polygon/line fall within reach of this road side?) — never as a
data source in its own right. This is the opposite of v5.3, where coverage was
inferred largely from buffered road geometry.

## Data sources and tiers

| Tier | Source | Records | Confidence |
|------|--------|---------|------------|
| authoritative | Westchester County GeoHub sidewalk polygons | 77,558 polygons | high |
| osm | OSM standalone `footway=sidewalk` lines (Overpass) | supplement only | medium |
| none | no sidewalk geometry within the adjacency buffer | — | none |

Functional class (and therefore the buffer width) comes from the OSM highway
network: **86.5%** of road segments matched an OSM `highway=*` feature; the
remaining **13.5%** fall back to the collector (25 m) buffer.

## Adjacency buffer (per functional class)

Each road side is offset and buffered; a sidewalk feature within the buffer
counts that side as covered. Buffer width scales with road class:

| Class group | OSM `highway` values | Buffer |
|-------------|----------------------|--------|
| local | residential, living_street, road | 15 m (~49.2 ft) |
| collector | tertiary(_link), unclassified, **fallback** | 25 m (~82.0 ft) |
| arterial | motorway(_link), trunk(_link), primary(_link), secondary(_link) | 35 m (~114.8 ft) |

`n_sides_covered` ∈ {0, 1, 2} maps to `coverage_type` ∈ {none, one_side,
both_sides}.

## Headline results — v6 vs v5.3

Percent of **road-miles** by coverage class (county total ≈ 5,327.6 mi):

| Coverage | v6 (% miles) | v5.3 (% miles) |
|----------|-------------:|---------------:|
| none | 63.11% | 77.24% |
| one_side | 11.68% | 8.88% |
| both_sides | 25.21% | 13.88% |
| **≥1 side (any)** | **36.89%** | **22.76%** |

(v5.3 one_side/both_sides recomputed from its 472.82 mi + 739.7 mi split; the
≥1-side figures are the published headlines.)

## Interpretation

The jump from 22.76% to 36.89% **does not** reflect new sidewalks built on the
ground. It reflects **more complete authoritative geometry**: v6 measures
against the County's surveyed sidewalk polygon layer rather than inferring
coverage from buffered road centerlines. The increase is a measurement/data
improvement, not a physical change in the built environment.

## Known limitations

- **13.5% fallback buffer.** Segments with no OSM highway match use a uniform
  25 m (collector) buffer, which over- or under-reaches on true local/arterial
  roads.
- **Side labeling is simplified.** `has_left`/`has_right` derive from an
  offset-sign (A/B) split of the road geometry, **not** strict geographic
  cardinal sides. `n_sides_covered` (0/1/2) is the reliable field; treat
  left/right as indicative only.
- **No field verification yet.** Coverage is geometric, not ground-truthed. See
  the validation plan below.
- **NYC border is context only.** 394 segments fall outside all 48 municipality
  polygons (NYC/Bronx border etc.); they carry `municipality = null` and are
  shown for context, not counted toward any municipality.

## Update cadence and provenance

- **Authoritative polygons:** Westchester County GeoHub (sidewalk feature
  service). Acquired **2026-05-28**.
- **OSM highways + footways:** OpenStreetMap via Overpass API. Acquired
  **2026-05-28**.
- **Municipality polygons:** `municipalities.geojson` (48 Westchester munis).
- **Cadence:** refresh authoritative + OSM pulls annually, or when the County
  republishes its sidewalk layer.

## Validation plan

A stratified random sample of **N = 400** segments — stratified by
(`functional_class` × `coverage_type`), proportional allocation with a floor of
~5 per non-empty stratum, fixed seed for reproducibility — is drawn by
`Technical/src/etl/build_validation_sample.py`. Each row carries the segment's
centroid lat/lon plus a Google Street View URL and a satellite URL so a reviewer
can ground-truth the predicted coverage. Output:
`Technical/docs/validation_sample_v6.csv` (committed) with blank
`verified_coverage` / `reviewer` / `notes` columns to fill during review.
