# lbc analytics

Local Streamlit website for decade-based, unsupervised spatial crime exploration.

```bash
.venv/bin/streamlit run app.py
```

Open http://localhost:8501. The previous Python dashboard is preserved in
`app_legacy.py`; the R/Shiny app is unchanged.

## Distance-decay clusters (default map)

Choose **Distance-decay incident clusters**. Incident latitude/longitude now determines
membership directly; no grid, tract, or neighborhood IDs enter the model. Adjust the
**Distance scale · metres** slider (100–750 m, default 250 m) above the map.
Gaussian support gives nearby incidents more influence: `exp(-0.5 * (distance/h)^2)`,
truncated at `3h`. Core locations exceed both minimum weighted support (default 10)
and the incident-weighted mean support multiplier (default 1.5). Core locations connect
within `h`; other locations attach to their nearest core within `h`, with deterministic
ties. Sparse border locations never bridge core groups. This is a custom method using
DBSCAN-style connectivity, not an implementation of standard DBSCAN.

Repeated geocodes retain incident multiplicity. Locations and distances use a local
equirectangular metre approximation centered on Long Beach. Radius searches use an
STRtree in batches rather than a full pairwise distance matrix. The model excludes
locations outside the city footprint. Exports include support, core status and
unique membership; cluster -1 means outside the selected clusters.

Rounded outlines are unions of 0.55h display buffers, not a square grid, convex hull,
KDE contour or exact crime boundary. Optional clustered-location dots are available
in the map's layer menu. Different envelopes may overlap; membership remains unique.
No edge correction is applied. Block geocodes, settings and partial-year coverage affect
the results. Preserve settings across years and do not equate cluster IDs across periods.

This view measures incident concentration. The Census rate comparisons remain separate
because their denominators are measured at tract scale; smaller rounded shapes would
imply unsupported exposure precision. Uploaded pedestrian rates retain their input grid.

## Working exposure comparisons

The map's **Compare locations using** menu now includes downloaded **ACS 2020–2024**
population, housing-unit and household-vehicle estimates, with 90% margins of error.
Residential burglary can be compared per 1,000 homes; vehicle theft and auto burglary
per 1,000 household vehicles. Residents provide a broader descriptive benchmark.
Distance-decay concentration and uploaded pedestrian-visit comparisons remain available.

The bundled download covers 135 tracts intersecting the study footprint. The analysis
uses native 2024 Census tract geometry, rather than estimating residents in 500 m cells.
Only tracts ≥99.9% inside the footprint with ≥100 denominator units and published
MOE ≤50% of the estimate enter the pooled reference, including zero-incident tracts.
The interface reports record/tract exclusions. Uncolored areas are not evidence of low crime.
Expectations equal each tract's exposure times the pooled rate. Ratios are stabilized as
`(observed + a)/(expected + a)`, with an adjustable default `a=5`; this is a fixed prior
sensitivity setting, not fitted empirical Bayes or statistical significance.

Rates describe the observed period and are **not annualized**. This fixed survey snapshot
is a recent comparison, not measured annual foot traffic, individual risk, or a control
for all crime predictors. Household vehicles omit visitors/parking duration. ACS uncertainty
is screened/disclosed but not propagated. Historical decades remain unsupported by this
benchmark. Source dates do not prove complete reporting. Geocoding and boundary exclusions
limit representativeness; the reference describes eligible tracts rather than the whole city.

Data and provenance: `data/exposure/acs2024_tracts.geojson` and `source.json`.
Original source: US Census Bureau; estimates delivered by the Census Reporter API mirror
(direct Census API required a key), geometry delivered by Census TIGERweb ACS2024.
Reproduce the download with `.venv/bin/python -m src.fetch_exposure`.
Public aggregate queries never transmit local crime records. The app reads bundled data
locally, so normal use does not require an API key or network data fetch.

## October 2026 map and historical-data update

The website uses a deep purple/lavender interface and a pale, tile-free vector cutout of Long Beach.
No surrounding-city imagery or labels are loaded. Click districts for annual counts or
neighborhoods for selected-period incident counts and leading offenses. Neighborhood
labels remain observation-only; the default clustering algorithm uses incident coordinates and distance decay.
Loaded records follows the selected periods and identifies its unit (incident,
district-year, or agency-year record).

Downloaded sources:

- California DOJ: **30 annual Long Beach agency rows, 1990–2019**, excluding CSU Long Beach.
- LBPD: **1,979 district-year rows, 2013–2019**, extracted by physical PDF column positions.
- Current official police reporting-district geometry: 316 features.

The 1990s and 2000s support citywide comparisons only. The 2010s district map is partial
(2013–2019). No historical coordinates or pedestrian exposure were found in these sources.
Current district/neighborhood boundaries are not asserted to be historically equivalent.
Source categories and reporting footprints can change over time. Do not combine city,
district, and incident counts: they represent overlapping data at different resolutions.

Original PDFs, source URLs, normalized CSVs, and row/annual-footer reconciliation outputs
are in `data/historical/`. Each district row sums exactly to its printed Part I count.
Some source footers differ from district sums; the app preserves district rows and
explains discrepancies. Part II counts are never used in map offense totals.

To reproduce acquisition and PDF extraction:

```bash
.venv/bin/pip install -r requirements-history.txt
.venv/bin/python -m src.fetch_historical
```

See [the Mermaid system diagram](docs/system.md).

## Current research interface

- Deep purple/lavender interface with independently selectable, contrasting period overlays.
- Non-overlapping historical windows: 1990–1999, 2000–2009, 2010–2019. The year 2020 belongs to the next decade.
- Property crime and interpersonal danger offense selection; fraud and financial offenses excluded from the current scope.
- Coordinate-based Gaussian distance decay and core connectivity by default, independent of neighborhood labels. Census benchmarks use native tracts; uploaded pedestrian comparisons use a fixed approximately 500 m grid.
- Optional pedestrian-visit adjustment, source coverage notices, CSV imports and analysis exports.
- Separate real-data preview for recent years. No synthetic historical hotspots.

The local snapshot contains 107,914 records from January 1, 2023 through August 12, 2026.
Historical incident locations and pedestrian exposure are **not included**; historical aggregate summaries are now downloaded separately. Years represented do not
prove complete reporting; recent 2026 coverage is partial. Historical CSV imports replace
the current snapshot for the session and do not write to disk.

## Input contracts

Incidents CSV: `id,date_reported,lat,lon,nibrs_offense,is_geocoded`.
Use unique stable IDs, ISO dates, WGS84 coordinates, and true only for actual geocodes.
Duplicate IDs are removed. Adapt historical offense coding to the explicit categories
in `src/hotspots.py` using a documented source crosswalk. Invalid dates and locations
do not enter the spatial analysis. The displayed selected/located counts reveal exclusions.

Exposure CSV: `x,y,year,pedestrian_visits`. Each cell-year must be unique, finite,
and positive. Use annual pedestrian visits, not a daily average or population count.
Download grid bounds from the website; the origin and cell sizes are fixed in
`src/hotspots.py`. Include zero-crime cells as well as occupied ones.
Adjusted analysis includes only cells with exposure in every study year and requires
incident records in every year. Verify temporal completeness independently.

Legacy grid raw reference = mean incident count among occupied cells (retained in code for reproducibility, no longer the default map). Pedestrian adjusted reference =
pooled incidents / visits among exposure-covered cells, including zero-crime cells.
Cells above the selected reference multiplier and minimum count connect by shared edges.
Cluster IDs are period-specific. These are descriptive concentrations, not significant
risk estimates. Foot traffic may not be the appropriate exposure for residential burglary
or vehicle theft; household and vehicle denominators should be evaluated separately.

[LBPD historical archive](https://www.longbeach.gov/police/crime-info/crime-statistics/crime-statistics-archive/)
contains historical summaries, but citywide totals cannot reconstruct spatial hotspots.
The next data acquisition requirement is comparable historical locations or small-area
counts plus matching historical exposure. Do not extrapolate modern traffic backward.

Police-budget research requires annual inflation-adjusted expenditure and staffing,
exposure and socioeconomic controls, reporting-regime checks, held-out temporal/spatial
prediction, and a causal comparison design addressing reverse causation. The current
website makes no claim that police spending increases or reduces crime.

## Verification

```bash
.venv/bin/python -m unittest discover -s tests
```

Tests cover decade boundaries, geocoding exclusion, connected components, exposure
normalization, zero-crime exposure cells, missing years, and duplicate exposure rejection.

---

## Original ingestion documentation

# Long Beach Crime Yearly Heatmap

Interactive Streamlit dashboard that visualises reported crime in the City of Long Beach as a yearly heatmap. Data comes straight from the official
[LBPD Criminal Incident Data](https://data.longbeach.gov/explore/dataset/lbpd-criminal-incident-data/)
feed on the Long Beach Opendatasoft portal; addresses are geocoded to lat/lon
via the free [US Census Bureau geocoder](https://geocoding.geo.census.gov/geocoder/).

## What you get

- **Year selector** — cluster incidents by calendar year (2023 through the
  current year, currently ~108k rows).
- **Two heatmap styles** (toggle in the sidebar):
  - **Point density** — Folium/Leaflet blurred density map of raw incident
    locations.
  - **By neighborhood** — choropleth of Long Beach's ~123 named
    neighborhoods, colored by raw incident count. Easier to read at a
    glance than the diffuse point heatmap; hover a neighborhood for its
    name and count.
- **Filters** — crime category, NIBRS offense category, and LBPD division.
- **KPIs** — total incidents, YoY delta, top category, geocoding coverage.
- **Secondary charts** — top 10 NIBRS offenses, monthly trend, day-of-week
  distribution, top 15 neighborhoods by incident count.

## Setup

Requires Python 3.10+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Build the dataset

One-shot pipeline (fetch + geocode + neighborhood assignment). First run
downloads ~19 MB of CSV, geocodes ~11.6k unique addresses, and fetches
neighborhood boundaries — a couple of minutes total. Subsequent runs are
incremental and take a few seconds.

```bash
python -m src.pipeline
```

Individual steps if you prefer:

```bash
python -m src.fetch_data                          # -> data/incidents.parquet
python -m src.geocode                              # -> data/incidents_geo.parquet
python -m src.neighborhoods                        # -> data/neighborhoods.geojson
python -m src.fetch_data --force                   # force fresh CSV re-download
python -m src.pipeline --refresh-neighborhoods     # force fresh boundary download
```

Artifacts written under `data/`:

| Path                          | Purpose                                                           |
| ----------------------------- | ------------------------------------------------------------------ |
| `data/incidents_raw.csv`      | Raw export from the LBPD Opendatasoft API                         |
| `data/incidents.parquet`      | Typed frame with `year`, `month`, `day_of_week`                   |
| `data/geocode_cache.sqlite`   | Per-address geocode cache (persistent)                            |
| `data/neighborhoods.geojson`  | Long Beach neighborhood boundary polygons (cached)                |
| `data/incidents_geo.parquet`  | Incidents joined with lat/lon + `neighborhood` (input to the app) |

## Run the dashboard

```bash
streamlit run app.py
```

Open <http://localhost:8501>.

## Data notes

- The upstream dataset intentionally **anonymizes addresses to the block**
  (e.g. `5600 HANBURY ST`), so hot spots on the heatmap are honest at the
  block level but not the exact-address level.
- Sexual-assault addresses are redacted by LBPD; those rows will be missing
  a location and are dropped from the map when *"Only show accurately
  geocoded incidents"* is enabled (the default).
- The US Census geocoder resolves ~92% of unique addresses. The remaining
  ~8% fall back to a per-division centroid so counts stay accurate, but
  they are hidden from the heatmap by default to avoid a misleading blob.
- The upstream `division` field mixes casings (`EAST` vs `East`); the
  fetcher normalises to uppercase so filters don't split a single division
  into duplicate buckets.
- Data currently ranges from 2023-01-01 through the most recent day
  published by LBPD (checked at fetch time).
- **Neighborhood boundaries** come from the City of Long Beach's official
  ArcGIS `Neighborhoods` FeatureServer (126 polygons, ~123 distinct names).
  The city flags this layer as outdated relative to the 2021 council
  redistricting, but it remains the only freely available neighborhood
  boundary source for Long Beach. Incidents are assigned to a neighborhood
  via point-in-polygon lookup on their geocoded lat/lon (using `shapely`);
  rows that only fell back to a division centroid are excluded from the
  choropleth and labeled `Unassigned / Outside City`.

## Project layout

```
.
|-- app.py                     # Streamlit dashboard
|-- requirements.txt
|-- src/
|   |-- __init__.py
|   |-- fetch_data.py          # LBPD Opendatasoft CSV export -> parquet
|   |-- geocode.py             # US Census batch geocoder + SQLite cache
|   |-- neighborhoods.py       # ArcGIS neighborhood boundaries + point-in-polygon join
|   `-- pipeline.py            # fetch + geocode + neighborhood orchestrator
`-- data/                      # generated artifacts (gitignored)
```

## Case-study pages and geocoding intake

The default landing page introduces the study and its three research questions. Navigation
separates Overview, Explore the map, Methods, Data & geocoding, and Findings & next steps.
Research plans are explicitly distinguished from completed findings.

The refreshed incident snapshot has 112,339 source rows and 111,597 unique IDs from
2023-01-01 through 2026-10-10. The location preparation run accepted 103,097 local matches
(92.4%); 8,500 records remain unlocated. See `data/incidents_geo.audit.json` for statuses.
These are block-address/intersection matches, not exact incident-position validation.
Older snapshot notes above are retained as original ingestion documentation.

```bash
.venv/bin/python -m src.prepare_locations --input data/incidents.parquet --output data/incidents_geo.parquet
# Historical public/approved address CSV:
.venv/bin/python -m src.prepare_locations --input path/to/addresses.csv --output data/historical_geocoded.csv
```

Required address-input fields: id, date_reported, nibrs_offense, anonymizedaddress.
Only unique address strings and the city/state are sent to US Census; incident IDs,
dates and offenses stay local. Numbered streets and explicit `STREET & STREET`
intersections are attempted. Only Match results inside the study window qualify.
Ambiguous, redacted, missing and out-of-window locations are null, never fallback centroids.
The shared cache avoids repeated requests; cached matches may come from earlier runs of
the current benchmark. Historical address validity must be independently reviewed.

The website Data & geocoding page offers the same intake, downloadable results, and a
session-only handoff to the map. Historical offense labels require a documented crosswalk;
unknown categories are flagged rather than guessed. CSVs containing coordinates can still
be loaded directly from the map's Import data control.

Historical incident locations remain unobtained. The official archive directs requests to
LBPD's PRA portal. `docs/historical-records-request.md` is a prepared, **unsent** request
for 1990–2019 anonymized incident locations, original offense codes, precision, and coverage.

## Map exploration layout

Map controls now sit above a full-width 680 px map. Recent incident hotspots are the default
for new map sessions and the overview CTA. Historical district and citywide views remain
explicit separate choices; no historical incident clusters have been fabricated.
Neighborhood boundaries default off, and can be enabled for observational summaries.
Connected hotspot cells are dissolved into one clickable display geometry per cluster;
cluster membership and incident counts are unchanged. Popups are bounded and scrollable,
auto-pan into view, and the map offers fullscreen exploration.

Major street centerlines come from the city's `street_types` ArcGIS layer, clipped to the
study boundary. Nine corridor labels provide orientation without an external city basemap.
Regenerate the locally cached street layer with `python -m src.fetch_streets`.
