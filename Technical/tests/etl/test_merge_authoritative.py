from pathlib import Path
import pytest


def test_pull_layer_returns_4326_gdf():
    """Smoke test: pulling the discovered sidewalk layer returns features in EPSG:4326."""
    from src.etl.merge_authoritative import pull_layer, SERVICE_URL, SIDEWALK_LAYER_ID
    if SIDEWALK_LAYER_ID is None:
        pytest.skip("No sidewalk layer discovered on Westchester GIS")
    gdf = pull_layer(SERVICE_URL, SIDEWALK_LAYER_ID, page_size=500)
    assert len(gdf) > 0
    assert gdf.crs.to_epsg() == 4326
    assert gdf.geometry.notna().all()
