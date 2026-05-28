"""Test PMTiles build from v5.3 sidewalk GeoJSON via tippecanoe."""
from pathlib import Path
from subprocess import run


SRC_GEOJSON = Path(
    "D:/Arcanum/Projects/Westchester2_Final/"
    "TAYLOR_DELIVERABLES_v5.3/westchester_sidewalk_v5.3.geojson"
).resolve()


def test_build_sidewalks_pmtiles(tmp_path):
    """Building tiles from v5.3 GeoJSON produces a valid PMTiles file."""
    from src.etl.build_tiles import build_sidewalk_tiles

    out = tmp_path / "sidewalks.pmtiles"
    build_sidewalk_tiles(SRC_GEOJSON, out, min_zoom=9, max_zoom=15)

    assert out.exists(), f"Expected PMTiles output at {out}"
    assert out.stat().st_size > 1_000_000, (
        f"PMTiles file is {out.stat().st_size} bytes, expected > 1 MB"
    )

    # Inspect header via pmtiles CLI (lives in WSL).
    from src.etl.build_tiles import _to_wsl_path
    meta = run(
        ["wsl", "pmtiles", "show", _to_wsl_path(out)],
        capture_output=True, text=True, check=True,
    )
    combined = (meta.stdout + meta.stderr).lower()
    assert "sidewalks" in combined or "westchester" in combined, (
        f"pmtiles show output did not mention sidewalks/westchester:\n{meta.stdout}\n{meta.stderr}"
    )
