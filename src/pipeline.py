"""One-shot pipeline: fetch LBPD data, geocode, assign neighborhoods.

Idempotent by design: rerunning after a successful run re-uses the cached
CSV (unless ``--refetch`` is passed) and only geocodes addresses that are
new since last run. Neighborhood boundaries are cached to disk and reused
unless ``--refresh-neighborhoods`` is passed.

Usage
-----
    python -m src.pipeline               # fetch (if missing) + geocode + neighborhoods
    python -m src.pipeline --refetch     # force fresh CSV download
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd

from . import fetch_data, geocode, neighborhoods, prepare_locations


def run(
    *,
    refetch: bool = False,
    refresh_neighborhoods: bool = False,
) -> Path:
    started = time.time()

    print("Step 1/3 - fetch incidents", file=sys.stderr)
    fetch_data.fetch(force=refetch)

    print("Step 2/3 - geocode addresses", file=sys.stderr)
    output = prepare_locations.run(geocode.DEFAULT_INPUT, geocode.DEFAULT_OUTPUT)

    print("Step 3/3 - assign neighborhoods", file=sys.stderr)
    if refresh_neighborhoods or not neighborhoods.DEFAULT_GEOJSON.exists():
        neighborhoods.download_geojson(neighborhoods.DEFAULT_GEOJSON)

    df = pd.read_parquet(output)
    df["neighborhood"] = neighborhoods.assign_neighborhoods(
        df, geojson_path=neighborhoods.DEFAULT_GEOJSON
    )
    df.to_parquet(output, index=False)
    print(
        f"Neighborhood coverage: "
        f"{(df['neighborhood'] != neighborhoods.UNASSIGNED).mean() * 100:.1f}%",
        file=sys.stderr,
    )

    elapsed = time.time() - started
    print(f"Pipeline complete in {elapsed:.1f}s -> {output}", file=sys.stderr)
    return output


def _cli() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--refetch",
        action="store_true",
        help="Force a fresh download of the LBPD CSV even if cached.",
    )
    p.add_argument(
        "--refresh-neighborhoods",
        action="store_true",
        help="Force a fresh download of the neighborhood boundaries.",
    )
    args = p.parse_args()
    run(refetch=args.refetch, refresh_neighborhoods=args.refresh_neighborhoods)


if __name__ == "__main__":
    _cli()
