"""One-shot pipeline: fetch LBPD data, geocode, produce dashboard input.

Idempotent by design: rerunning after a successful run re-uses the cached
CSV (unless ``--refetch`` is passed) and only geocodes addresses that are
new since last run.

Usage
-----
    python -m src.pipeline               # fetch (if missing) + geocode
    python -m src.pipeline --refetch     # force fresh download
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import fetch_data, geocode


def run(*, refetch: bool = False) -> Path:
    started = time.time()

    print("Step 1/2 - fetch incidents", file=sys.stderr)
    fetch_data.fetch(force=refetch)

    print("Step 2/2 - geocode addresses", file=sys.stderr)
    output = geocode.run()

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
    args = p.parse_args()
    run(refetch=args.refetch)


if __name__ == "__main__":
    _cli()
