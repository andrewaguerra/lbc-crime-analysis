"""Fixed-grid, unsupervised spatial components; no neighborhood targets."""
import numpy as np
import pandas as pd

DECADES = {"1990–1999": (1990, 2000), "2000–2009": (2000, 2010), "2010–2019": (2010, 2020)}
COLORS = ["#9638ef", "#00ac99", "#f27a14"]
PROPERTY = ["Petty Theft (< $950)", "Grand Theft (>= $950)", "Motor Vehicle Theft", "Auto Burglary", "Burglary - Residential", "Burglary - Commercial", "Burglary - Garage", "Burglary - Other", "Bike Theft", "Destruction/Damage/Vandalism of Property", "Arson"]
VIOLENT = ["Robbery", "Simple Assault", "Aggravated Assault", "Intimidation", "Weapon Law Violations", "Murder and Nonnegligent Manslaughter"]
# Fixed ~500 m local grid, anchored identically across all years.
LAT_STEP = 500 / 111320
LON_STEP = 500 / (111320 * np.cos(np.radians(33.77)))


def normalize(df):
    required = {"id", "date_reported", "lat", "lon", "nibrs_offense", "is_geocoded"}
    if required - set(df.columns):
        raise ValueError("Missing incident columns: " + ", ".join(sorted(required - set(df.columns))))
    d = df.copy()
    d["date_reported"] = pd.to_datetime(d.date_reported, errors="coerce", utc=True)
    for col in ["lat", "lon"]:
        d[col] = pd.to_numeric(d[col], errors="coerce")
    d["is_geocoded"] = d.is_geocoded.astype(str).str.lower().isin(["true", "1"])
    d["year"] = d.date_reported.dt.year
    if d.id.isna().any() or d.id.astype(str).str.strip().eq("").any():
        raise ValueError("Every incident needs a nonempty stable id.")
    return d.drop_duplicates("id")


def assign_cells(d):
    d = d.loc[d.is_geocoded & d.lat.between(33.70, 33.90) & d.lon.between(-118.27, -118.06)].copy()
    d["x"] = np.floor((d.lon + 118.27) / LON_STEP).astype(int)
    d["y"] = np.floor((d.lat - 33.70) / LAT_STEP).astype(int)
    return d


def exposure_frame(d):
    required = {"x", "y", "year", "pedestrian_visits"}
    if required - set(d.columns):
        raise ValueError("Exposure requires x, y, year, pedestrian_visits.")
    d = d.copy()
    for c in required:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    if not np.isfinite(d[list(required)].to_numpy()).all() or (d.pedestrian_visits <= 0).any():
        raise ValueError("Exposure values must be finite; visits must be positive.")
    if any((d[c] % 1 != 0).any() for c in ["x", "y", "year"]):
        raise ValueError("Grid coordinates and years must be integers.")
    if d.duplicated(["x", "y", "year"]).any():
        raise ValueError("Exposure must have exactly one row per cell and year.")
    return d


def analyze(d, years, offenses, exposure=None, adjusted=False, threshold=1.5, minimum=5):
    start, end = years
    scoped = d.loc[d.year.ge(start) & d.year.lt(end) & d.nibrs_offense.isin(offenses)]
    located = assign_cells(scoped)
    counts = located.groupby(["x", "y"]).size().rename("incidents").reset_index()
    if adjusted:
        if exposure is None:
            raise ValueError("Upload matching annual pedestrian exposure to enable adjusted clusters.")
        e = exposure.loc[exposure.year.ge(start) & exposure.year.lt(end)]
        e = e.groupby(["x", "y"]).agg(visits=("pedestrian_visits", "sum"), years=("year", "nunique")).reset_index()
        e = e.loc[e.years.eq(end-start)]
        # Require all study years in incidents too; avoids dividing partial crime data by full exposure.
        if set(range(start, end)) - set(d.year.dropna().astype(int)):
            raise ValueError("Adjusted analysis requires incident records in every year of this period; verify full-year coverage with the source.")
        cells = e.merge(counts, on=["x", "y"], how="left").fillna({"incidents": 0})
        if cells.empty:
            raise ValueError("No cells have exposure for every year of this period.")
        baseline = cells.incidents.sum() / cells.visits.sum()
        cells["rate"] = cells.incidents / cells.visits * 10000
        cells["score"] = cells.incidents / cells.visits / baseline if baseline else 0.
    else:
        cells = counts.copy()
        cells["rate"] = np.nan
        cells["score"] = cells.incidents / cells.incidents.mean() if len(cells) else pd.Series(dtype=float)
    cells["cluster"] = -1
    eligible = cells.loc[(cells.score >= threshold) & (cells.incidents >= minimum)]
    pending = set(zip(eligible.x.astype(int), eligible.y.astype(int)))
    labels = {}
    cluster = 0
    while pending:
        seed = min(pending)
        pending.remove(seed)
        stack = [seed]
        while stack:
            x, y = stack.pop()
            labels[(x, y)] = cluster
            for p in [(x-1,y),(x+1,y),(x,y-1),(x,y+1)]:
                if p in pending:
                    pending.remove(p)
                    stack.append(p)
        cluster += 1
    cells["cluster"] = [labels.get((int(x), int(y)), -1) for x,y in zip(cells.x, cells.y)]
    return cells, {"selected": len(scoped), "located": len(located), "matched": int(cells.incidents.sum()), "clusters": cluster}


def bounds(x, y):
    return [[33.70 + y*LAT_STEP, -118.27 + x*LON_STEP], [33.70 + (y+1)*LAT_STEP, -118.27 + (x+1)*LON_STEP]]
