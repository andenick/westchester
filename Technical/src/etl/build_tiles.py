"""Build PMTiles from sidewalk GeoJSON using tippecanoe (via WSL).

The v5.3 source GeoJSON is in EPSG:2260 (NY State Plane, feet); tippecanoe
needs EPSG:4326. We reproject to a temporary GeoJSON, then invoke tippecanoe.
"""
from pathlib import Path
from subprocess import run
import tempfile

import geopandas as gpd


def _to_wsl_path(p: Path) -> str:
    """Convert a Windows absolute path to its /mnt/<drive>/... WSL form."""
    p = Path(p).resolve()
    posix = p.as_posix()
    drive, _, rest = posix.partition(":")
    return f"/mnt/{drive.lower()}{rest}"


def _reproject_to_4326(src: Path, dst: Path) -> None:
    gdf = gpd.read_file(src)
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(epsg=4326)
    gdf.to_file(dst, driver="GeoJSON")


def build_sidewalk_tiles(
    src: Path,
    out: Path,
    min_zoom: int = 9,
    max_zoom: int = 15,
    layer_name: str = "sidewalks",
) -> None:
    """Run tippecanoe (via WSL) to build a PMTiles archive from a GeoJSON.

    Reprojects ``src`` to EPSG:4326 first if it is in another CRS.
    """
    src = Path(src).resolve()
    out = Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        reprojected = Path(tmpdir) / "src_4326.geojson"
        _reproject_to_4326(src, reprojected)

        cmd = [
            "wsl", "tippecanoe",
            f"--minimum-zoom={min_zoom}",
            f"--maximum-zoom={max_zoom}",
            "--projection=EPSG:4326",
            "--drop-densest-as-needed",
            "--extend-zooms-if-still-dropping",
            f"--layer={layer_name}",
            "--force",
            "-o", _to_wsl_path(out),
            _to_wsl_path(reprojected),
        ]
        run(cmd, check=True)


# --- v6 convenience entry point -------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[3]  # Westchester/
V6_SRC = PROJECT_ROOT / "Technical/data/processed/westchester_sidewalk_v6_enriched.geojson"
V6_OUT = PROJECT_ROOT / "Technical/src/webmap/public/data/westchester-sidewalks-v6.pmtiles"


def build_v6_tiles() -> None:
    """Tile the municipality-enriched v6 GeoJSON to the public webmap data dir.

    All segment properties (road_id, coverage_type, has_left, has_right,
    n_sides_covered, source_tier, confidence, municipality, functional_class,
    road_length_ft, ...) are preserved — tippecanoe keeps every property when no
    ``--exclude`` is passed. Layer name is ``sidewalks`` so the frontend swap to
    v6 is a one-line URL change.
    """
    build_sidewalk_tiles(V6_SRC, V6_OUT, min_zoom=9, max_zoom=15, layer_name="sidewalks")
    print(f"Wrote {V6_OUT} ({V6_OUT.stat().st_size / 1_000_000:.1f} MB)")


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 2 and sys.argv[1] == "v6":
        build_v6_tiles()
    else:
        src, out = Path(sys.argv[1]), Path(sys.argv[2])
        build_sidewalk_tiles(src, out)
        print(f"Wrote {out} ({out.stat().st_size / 1_000_000:.1f} MB)")
