"""Geocode LBPD anonymized addresses to lat/lon coordinates.

Uses the free `US Census Bureau batch geocoder
<https://geocoding.geo.census.gov/geocoder/>`_ which accepts up to
~10,000 rows per POST and requires no API key.

Results are persisted in a SQLite cache so that only unseen addresses hit
the network on subsequent runs.

Usage
-----
    python -m src.geocode
    python -m src.geocode --input data/incidents.parquet \
                          --output data/incidents_geo.parquet
"""

from __future__ import annotations

import argparse
import io
import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd
import requests
from tqdm import tqdm

CENSUS_BATCH_URL = (
    "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
)
CENSUS_BENCHMARK = "Public_AR_Current"
BATCH_SIZE = 5000  # comfortably under the 10k documented cap
REQUEST_TIMEOUT = 600  # census can be slow on cold batches

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_INPUT = DEFAULT_DATA_DIR / "incidents.parquet"
DEFAULT_OUTPUT = DEFAULT_DATA_DIR / "incidents_geo.parquet"
DEFAULT_CACHE = DEFAULT_DATA_DIR / "geocode_cache.sqlite"

# City centroid used as a fallback for un-geocoded rows and as the map
# center in the Streamlit UI.
LONG_BEACH_LAT = 33.7701
LONG_BEACH_LON = -118.1937

# Rough centroids per LBPD division for a slightly better fallback than
# the city-wide centroid. Coordinates are eyeballed but placed within each
# division's territory.
DIVISION_CENTROIDS: dict[str, tuple[float, float]] = {
    "NORTH": (33.844, -118.171),
    "EAST": (33.788, -118.117),
    "WEST": (33.796, -118.222),
    "SOUTH": (33.767, -118.190),
    "PORT": (33.755, -118.216),
}


@dataclass(frozen=True)
class GeocodeResult:
    address: str
    lat: float | None
    lon: float | None
    match_type: str  # "Match" | "No_Match" | "Tie" | "Error"
    match_quality: str  # "Exact" | "Non_Exact" | ""
    matched_address: str


# ---------------------------------------------------------------------------
# SQLite cache
# ---------------------------------------------------------------------------


def _connect(cache_path: Path) -> sqlite3.Connection:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(cache_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS geocode_cache (
            address         TEXT PRIMARY KEY,
            lat             REAL,
            lon             REAL,
            match_type      TEXT,
            match_quality   TEXT,
            matched_address TEXT,
            updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    return conn


def _load_cache(conn: sqlite3.Connection) -> dict[str, GeocodeResult]:
    cur = conn.execute(
        "SELECT address, lat, lon, match_type, match_quality, matched_address "
        "FROM geocode_cache"
    )
    return {
        row[0]: GeocodeResult(
            address=row[0],
            lat=row[1],
            lon=row[2],
            match_type=row[3] or "",
            match_quality=row[4] or "",
            matched_address=row[5] or "",
        )
        for row in cur.fetchall()
    }


def _upsert(conn: sqlite3.Connection, results: Iterable[GeocodeResult]) -> None:
    conn.executemany(
        """
        INSERT INTO geocode_cache
            (address, lat, lon, match_type, match_quality, matched_address,
             updated_at)
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(address) DO UPDATE SET
            lat = excluded.lat,
            lon = excluded.lon,
            match_type = excluded.match_type,
            match_quality = excluded.match_quality,
            matched_address = excluded.matched_address,
            updated_at = CURRENT_TIMESTAMP
        """,
        [
            (
                r.address,
                r.lat,
                r.lon,
                r.match_type,
                r.match_quality,
                r.matched_address,
            )
            for r in results
        ],
    )
    conn.commit()


# ---------------------------------------------------------------------------
# Census batch geocoding
# ---------------------------------------------------------------------------


def _build_batch_csv(addresses: list[str]) -> bytes:
    """Return a Census-batch-formatted CSV as bytes.

    Format is: Unique ID, Street address, City, State, ZIP.
    """
    rows = []
    for i, addr in enumerate(addresses):
        safe = addr.replace('"', "").replace(",", "")
        rows.append(f'{i},"{safe}","Long Beach","CA",""')
    return ("\n".join(rows) + "\n").encode("utf-8")


def _parse_batch_response(
    text: str, addresses: list[str]
) -> list[GeocodeResult]:
    """Parse the semi-CSV response body returned by the Census geocoder."""
    # Response columns (per Census documentation):
    #   id, input_address, match_status, match_quality,
    #   matched_address, "lon,lat", tigerlineid, side
    # Missing coordinates come back as an empty field.
    df = pd.read_csv(
        io.StringIO(text),
        header=None,
        names=[
            "id",
            "input",
            "match_status",
            "match_quality",
            "matched_address",
            "coords",
            "tigerlineid",
            "side",
        ],
        dtype=str,
        keep_default_na=False,
    )

    results: list[GeocodeResult] = []
    by_id = {int(row["id"]): row for _, row in df.iterrows()}
    for i, addr in enumerate(addresses):
        row = by_id.get(i)
        if row is None:
            results.append(
                GeocodeResult(addr, None, None, "Error", "", "")
            )
            continue
        lat: float | None = None
        lon: float | None = None
        coords = (row.get("coords") or "").strip()
        if coords:
            try:
                lon_s, lat_s = coords.split(",")
                lon = float(lon_s)
                lat = float(lat_s)
            except ValueError:
                pass
        results.append(
            GeocodeResult(
                address=addr,
                lat=lat,
                lon=lon,
                match_type=row.get("match_status") or "",
                match_quality=row.get("match_quality") or "",
                matched_address=row.get("matched_address") or "",
            )
        )
    return results


def _geocode_batch(
    addresses: list[str], *, session: requests.Session
) -> list[GeocodeResult]:
    csv_bytes = _build_batch_csv(addresses)
    files = {
        "addressFile": ("addresses.csv", csv_bytes, "text/csv"),
    }
    data = {"benchmark": CENSUS_BENCHMARK}
    resp = session.post(
        CENSUS_BATCH_URL,
        files=files,
        data=data,
        timeout=REQUEST_TIMEOUT,
    )
    resp.raise_for_status()
    return _parse_batch_response(resp.text, addresses)


def geocode_addresses(
    addresses: list[str],
    *,
    cache_path: Path = DEFAULT_CACHE,
    batch_size: int = BATCH_SIZE,
) -> dict[str, GeocodeResult]:
    """Geocode ``addresses``, using the SQLite cache to skip repeats."""
    conn = _connect(cache_path)
    try:
        cache = _load_cache(conn)
        to_fetch = [a for a in addresses if a not in cache]
        print(
            f"Cache hits: {len(addresses) - len(to_fetch):,} / "
            f"{len(addresses):,}; geocoding {len(to_fetch):,} new addresses",
            file=sys.stderr,
        )

        if to_fetch:
            session = requests.Session()
            bar = tqdm(
                total=len(to_fetch),
                unit="addr",
                desc="Census geocoder",
                file=sys.stderr,
            )
            for start in range(0, len(to_fetch), batch_size):
                chunk = to_fetch[start : start + batch_size]
                try:
                    results = _geocode_batch(chunk, session=session)
                except requests.RequestException as exc:
                    print(
                        f"\nBatch starting at {start} failed: {exc}. "
                        "Sleeping 30s and retrying once.",
                        file=sys.stderr,
                    )
                    time.sleep(30)
                    results = _geocode_batch(chunk, session=session)

                _upsert(conn, results)
                for r in results:
                    cache[r.address] = r
                bar.update(len(chunk))
            bar.close()

        return cache
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Join lat/lon back onto incidents
# ---------------------------------------------------------------------------


def _apply_fallback(row: pd.Series) -> pd.Series:
    """Fill missing coords with a division centroid (or city centroid)."""
    if pd.notna(row["lat"]) and pd.notna(row["lon"]):
        row["is_geocoded"] = True
        return row
    div = row.get("division")
    lat, lon = DIVISION_CENTROIDS.get(
        div, (LONG_BEACH_LAT, LONG_BEACH_LON)
    )
    row["lat"] = lat
    row["lon"] = lon
    row["is_geocoded"] = False
    return row


def enrich_incidents_with_coords(
    incidents: pd.DataFrame,
    cache: dict[str, GeocodeResult],
) -> pd.DataFrame:
    df = incidents.copy()

    lat_map = {a: r.lat for a, r in cache.items()}
    lon_map = {a: r.lon for a, r in cache.items()}
    match_map = {a: r.match_type for a, r in cache.items()}
    quality_map = {a: r.match_quality for a, r in cache.items()}

    df["lat"] = df["anonymizedaddress"].map(lat_map).astype("Float64")
    df["lon"] = df["anonymizedaddress"].map(lon_map).astype("Float64")
    df["geocode_status"] = (
        df["anonymizedaddress"].map(match_map).astype("string")
    )
    df["geocode_quality"] = (
        df["anonymizedaddress"].map(quality_map).astype("string")
    )

    df["is_geocoded"] = df["lat"].notna() & df["lon"].notna()

    # Fill remaining nulls with division centroid so map layers can still
    # render them; callers can filter on ``is_geocoded``.
    missing = ~df["is_geocoded"]
    if missing.any():
        div_lat = df.loc[missing, "division"].map(
            lambda d: DIVISION_CENTROIDS.get(d, (LONG_BEACH_LAT, LONG_BEACH_LON))[0]
        )
        div_lon = df.loc[missing, "division"].map(
            lambda d: DIVISION_CENTROIDS.get(d, (LONG_BEACH_LAT, LONG_BEACH_LON))[1]
        )
        df.loc[missing, "lat"] = div_lat.astype("Float64").values
        df.loc[missing, "lon"] = div_lon.astype("Float64").values

    # Convert to plain float for parquet friendliness.
    df["lat"] = df["lat"].astype(float)
    df["lon"] = df["lon"].astype(float)
    return df


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def run(
    *,
    input_path: Path = DEFAULT_INPUT,
    output_path: Path = DEFAULT_OUTPUT,
    cache_path: Path = DEFAULT_CACHE,
    batch_size: int = BATCH_SIZE,
) -> Path:
    if not input_path.exists():
        raise SystemExit(
            f"Missing incidents parquet at {input_path}. "
            "Run `python -m src.fetch_data` first."
        )
    incidents = pd.read_parquet(input_path)
    unique_addresses = (
        incidents["anonymizedaddress"].dropna().unique().tolist()
    )
    print(
        f"Loaded {len(incidents):,} incidents "
        f"({len(unique_addresses):,} unique addresses)",
        file=sys.stderr,
    )

    cache = geocode_addresses(
        unique_addresses,
        cache_path=cache_path,
        batch_size=batch_size,
    )

    enriched = enrich_incidents_with_coords(incidents, cache)
    coverage = enriched["is_geocoded"].mean() * 100
    print(
        f"Geocoding coverage: {coverage:.1f}% "
        f"({enriched['is_geocoded'].sum():,} / {len(enriched):,})",
        file=sys.stderr,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    enriched.to_parquet(output_path, index=False)
    print(
        f"Wrote {output_path} ({output_path.stat().st_size / 1e6:.1f} MB)",
        file=sys.stderr,
    )
    return output_path


def _cli() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    p.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    p.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    p.add_argument("--batch-size", type=int, default=BATCH_SIZE)
    args = p.parse_args()
    run(
        input_path=args.input,
        output_path=args.output,
        cache_path=args.cache,
        batch_size=args.batch_size,
    )


if __name__ == "__main__":
    _cli()
