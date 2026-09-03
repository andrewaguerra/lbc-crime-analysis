"""Fetch LBPD Criminal Incident Data from the Long Beach Opendatasoft portal.

The Opendatasoft records endpoint caps ``offset + limit`` at 10,000, but the
sibling ``exports`` endpoint streams the full dataset in a single HTTP call.
We use ``exports/csv`` because it is the least brittle way to grab all
~108k rows and keeps memory usage low via streaming.

Usage
-----
    python -m src.fetch_data                    # writes data/incidents.parquet
    python -m src.fetch_data --force            # ignore cached CSV, refetch
    python -m src.fetch_data --output foo.parquet
"""

from __future__ import annotations

import argparse
import io
import sys
import time
from pathlib import Path

import pandas as pd
import requests

DATASET_ID = "lbpd-criminal-incident-data"
EXPORT_URL = (
    f"https://data.longbeach.gov/api/explore/v2.1/catalog/datasets/"
    f"{DATASET_ID}/exports/csv"
)

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_RAW_CSV = DEFAULT_DATA_DIR / "incidents_raw.csv"
DEFAULT_OUTPUT = DEFAULT_DATA_DIR / "incidents.parquet"

# Columns we expect from the API. Verified via metadata endpoint.
EXPECTED_COLUMNS = [
    "id",
    "date_reported",
    "hour",
    "reporting_district",
    "beat",
    "division",
    "ucr_code",
    "crime_category",
    "nibrs_offense",
    "nibrs_offense_category",
    "offense_location",
    "anonymizedaddress",
]


def download_csv(
    dest: Path, *, timeout: int = 300, chunk_size: int = 1 << 15
) -> Path:
    """Stream the LBPD CSV export to ``dest`` and return the path."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")

    print(f"Downloading {EXPORT_URL} -> {dest}", file=sys.stderr)
    started = time.time()

    with requests.get(EXPORT_URL, stream=True, timeout=timeout) as resp:
        resp.raise_for_status()
        total_bytes = 0
        with tmp.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=chunk_size):
                if not chunk:
                    continue
                fh.write(chunk)
                total_bytes += len(chunk)
    tmp.replace(dest)

    elapsed = time.time() - started
    print(
        f"Downloaded {total_bytes / 1e6:.1f} MB in {elapsed:.1f}s",
        file=sys.stderr,
    )
    return dest


def load_csv_to_frame(csv_path: Path) -> pd.DataFrame:
    """Read the LBPD CSV into a well-typed DataFrame."""
    # The export uses ';' as the delimiter (Opendatasoft default).
    df = pd.read_csv(
        csv_path,
        sep=";",
        dtype={
            "id": "string",
            "hour": "string",
            "reporting_district": "string",
            "division": "string",
            "ucr_code": "string",
            "crime_category": "string",
            "nibrs_offense": "string",
            "nibrs_offense_category": "string",
            "offense_location": "string",
            "anonymizedaddress": "string",
        },
        parse_dates=["date_reported"],
        low_memory=False,
    )

    missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
    if missing:
        raise RuntimeError(
            f"Unexpected schema; missing columns: {missing}. "
            f"Got: {list(df.columns)}"
        )

    # ``beat`` may contain nulls -> keep as nullable Int64.
    if "beat" in df.columns:
        df["beat"] = pd.to_numeric(df["beat"], errors="coerce").astype("Int64")

    # The upstream feed mixes casings for ``division`` (e.g. "EAST" and
    # "East"). Normalize to uppercase so downstream filters/joins don't
    # split the same division into duplicate buckets.
    if "division" in df.columns:
        df["division"] = df["division"].str.upper().astype("string")

    # Derive convenience columns used downstream.
    df["year"] = df["date_reported"].dt.year.astype("Int64")
    df["month"] = df["date_reported"].dt.month.astype("Int64")
    df["day_of_week"] = df["date_reported"].dt.day_name().astype("string")

    return df


def write_parquet(df: pd.DataFrame, output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(output, index=False)
    return output


def fetch(
    *,
    output: Path = DEFAULT_OUTPUT,
    raw_csv: Path = DEFAULT_RAW_CSV,
    force: bool = False,
) -> Path:
    """End-to-end: download CSV if needed, write typed parquet, return path."""
    if force or not raw_csv.exists():
        download_csv(raw_csv)
    else:
        print(f"Reusing cached CSV at {raw_csv} (pass --force to refetch)",
              file=sys.stderr)

    df = load_csv_to_frame(raw_csv)
    print(f"Loaded {len(df):,} incidents", file=sys.stderr)
    print(
        "Date range:",
        df["date_reported"].min().date(),
        "->",
        df["date_reported"].max().date(),
        file=sys.stderr,
    )

    path = write_parquet(df, output)
    print(f"Wrote {path} ({path.stat().st_size / 1e6:.1f} MB)", file=sys.stderr)
    return path


def _cli() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    p.add_argument("--raw-csv", type=Path, default=DEFAULT_RAW_CSV)
    p.add_argument(
        "--force",
        action="store_true",
        help="Re-download even if the raw CSV is already present.",
    )
    args = p.parse_args()
    fetch(output=args.output, raw_csv=args.raw_csv, force=args.force)


if __name__ == "__main__":
    _cli()
