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
