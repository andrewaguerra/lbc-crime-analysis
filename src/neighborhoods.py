"""Long Beach neighborhood boundaries + point-in-polygon assignment.

Boundary source: the City of Long Beach's official (if slightly dated,
pre-2021-redistricting) ``Neighborhoods`` layer, published as an ArcGIS
FeatureServer with no API key required:

    https://services6.arcgis.com/yCArG7wGXGyWLqav/arcgis/rest/services/Neighborhoods/FeatureServer

The layer has 126 polygon features covering ~123 distinct neighborhood
names (a few neighborhoods are split into multiple polygons). All
features fit in a single query, so no pagination is needed.

Usage
-----
    python -m src.neighborhoods              # writes data/neighborhoods.geojson
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd
import requests
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

FEATURE_SERVER_QUERY_URL = (
    "https://services6.arcgis.com/yCArG7wGXGyWLqav/arcgis/rest/services/"
    "Neighborhoods/FeatureServer/0/query"
)

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_GEOJSON = DEFAULT_DATA_DIR / "neighborhoods.geojson"

NAME_FIELD = "NEIGHBOR_NAME"
UNASSIGNED = "Unassigned / Outside City"


def download_geojson(dest: Path = DEFAULT_GEOJSON, *, timeout: int = 60) -> Path:
    """Fetch the full neighborhoods layer as GeoJSON and cache it to disk."""
    params = {
        "where": "1=1",
        "outFields": f"OBJECTID,{NAME_FIELD}",
        "outSR": "4326",
        "f": "geojson",
        "resultRecordCount": "2000",  # comfortably above the ~126 features
    }
    print(f"Fetching neighborhood boundaries -> {dest}", file=sys.stderr)
    resp = requests.get(FEATURE_SERVER_QUERY_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()

    features = data.get("features", [])
    if not features:
        raise RuntimeError(f"No features returned: {data}")
    if data.get("properties", {}).get("exceededTransferLimit"):
        raise RuntimeError(
            "Server-side pagination needed but not implemented "
            f"(got {len(features)} features)."
        )

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(data))
    print(f"Wrote {len(features)} neighborhood features to {dest}", file=sys.stderr)
    return dest


def load_geojson(path: Path = DEFAULT_GEOJSON, *, refresh: bool = False) -> dict:
    if refresh or not path.exists():
        download_geojson(path)
    return json.loads(path.read_text())


class NeighborhoodIndex:
    """Spatial index for fast point -> neighborhood-name lookups."""

    def __init__(self, geojson: dict):
        self._names: list[str] = []
        self._geoms = []
        for feat in geojson["features"]:
            geom = feat.get("geometry")
            if geom is None:
                continue
            name = feat["properties"].get(NAME_FIELD) or UNASSIGNED
            self._geoms.append(shape(geom))
            self._names.append(name)
        self._tree = STRtree(self._geoms)

    @classmethod
    def load(cls, path: Path = DEFAULT_GEOJSON, *, refresh: bool = False) -> "NeighborhoodIndex":
        return cls(load_geojson(path, refresh=refresh))

    def lookup(self, lon: float, lat: float) -> str:
        pt = Point(lon, lat)
        # query() returns candidate indices whose bounding box intersects;
        # verify with a real containment/intersection test since bounding
        # boxes can overlap without the polygon actually containing pt.
        for idx in self._tree.query(pt):
            geom = self._geoms[idx]
            if geom.contains(pt) or geom.intersects(pt):
                return self._names[idx]
        return UNASSIGNED

    def assign(self, lats: pd.Series, lons: pd.Series) -> pd.Series:
        """Vectorized-ish assignment; returns a Series of neighborhood names."""
        return pd.Series(
            [self.lookup(lon, lat) for lat, lon in zip(lats, lons)],
            index=lats.index,
            dtype="string",
        )


def assign_neighborhoods(
    df: pd.DataFrame,
    *,
    lat_col: str = "lat",
    lon_col: str = "lon",
    geojson_path: Path = DEFAULT_GEOJSON,
    only_geocoded_col: str | None = "is_geocoded",
) -> pd.Series:
    """Return a Series of neighborhood names aligned to ``df``'s index.

    Rows where ``only_geocoded_col`` is False (i.e. fell back to a division
    centroid) are labeled ``UNASSIGNED`` rather than spatially joined, since
    their coordinates are not real locations.
    """
    index = NeighborhoodIndex.load(geojson_path)
    result = pd.Series(UNASSIGNED, index=df.index, dtype="string")

    mask = df[lat_col].notna() & df[lon_col].notna()
    if only_geocoded_col is not None and only_geocoded_col in df.columns:
        mask &= df[only_geocoded_col].astype(bool)

    if mask.any():
        result.loc[mask] = index.assign(df.loc[mask, lat_col], df.loc[mask, lon_col])
    return result


def _cli() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, default=DEFAULT_GEOJSON)
    p.add_argument("--refresh", action="store_true")
    args = p.parse_args()
    if args.refresh or not args.output.exists():
        download_geojson(args.output)
    else:
        print(f"Already cached at {args.output} (pass --refresh to redownload)")


if __name__ == "__main__":
    _cli()
