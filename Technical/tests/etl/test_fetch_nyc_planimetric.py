import pytest


def test_pull_border_returns_4326_polygons():
    from src.etl.fetch_nyc_planimetric import pull_border

    gdf = pull_border(limit=2000)
    # Border strip should have at least some sidewalks
    assert len(gdf) > 0
    assert gdf.crs.to_epsg() == 4326
    # Geometry should be polygonal (planimetric sidewalks are polygons)
    geom_types = set(gdf.geometry.geom_type.unique())
    assert geom_types & {"Polygon", "MultiPolygon"}
