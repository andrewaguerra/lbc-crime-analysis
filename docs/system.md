# lbc analytics system

```mermaid
flowchart TD
    DOJ[California DOJ annual agency data] --> City[Long Beach totals: 1990–2019]
    PDF[LBPD annual district PDFs] --> Parse[Coordinate-aware extraction and reconciliation]
    Parse --> District[District summaries: 2013–2019]
    Feed[LBPD recent feed or historical incident CSV] --> Clean[Validate, deduplicate, geocode]
    Clean --> Filter[Selected periods and offenses]
    Filter --> Points[Incident coordinates in local metres]
    Points --> Decay[Gaussian distance-decayed support]
    Decay --> Core[Dense core locations linked by distance]
    Core --> Members[Nearest-core border assignment; sparse locations remain outside]
    Members --> Envelopes[Rounded cluster display envelopes]
    Envelopes --> Map
    Members --> Metrics
    Filter --> Grid[500 m grid for uploaded pedestrian denominators only]
    Traffic[Optional annual pedestrian exposure] --> Grid
    Grid --> Cluster[Unsupervised hotspot components]
    ACS[ACS 2020–2024 estimates via Census Reporter] --> Exposure[Residents, housing units, household vehicles + margins]
    Tiger[Census TIGERweb 2024 tract geometry] --> Tracts[Assign incident coordinates to Census tracts]
    Filter --> Tracts
    Exposure --> Rates[Coverage checks + observed-period rates]
    Tracts --> Rates
    Rates --> Stabilize[Stabilized relative rates + adjacent tract hotspots]
    Stabilize --> Map
    Rates --> Metrics
    Filter --> Observe[Observational neighborhood summaries]
    Boundaries[Neighborhood and district geometry] --> Observe
    Boundaries --> Map[Long Beach-only vector map]
    City --> Map
    District --> Map
    Observe --> Map
    Cluster --> Map
    Choice[Selected periods] --> City
    Choice --> District
    Choice --> Filter
    City --> Metrics[Selection-scoped record counts and CSV exports]
    District --> Metrics
    Filter --> Metrics
```

Neighborhood labels and district summaries never enter the clustering path.
The default distance-decay model never receives grid or Census tract IDs.
Gaussian support is truncated at three distance scales; core locations connect
within one scale. Border locations cannot bridge clusters. The reference is
incident-weighted mean support at observed coordinates. Display envelopes buffer
member locations by 55% of the scale; they are not KDE contours or adjusted risks.
Historical city totals are displayed at agency/city scale, not allocated to smaller areas.
2013–2019 district counts are observations using current reference geometry; boundary
continuity has not been established. Historical incident clustering remains blocked by
missing incident coordinates, and adjusted clustering needs historical pedestrian exposure.

Recent Census comparisons use a fixed 2020–2024 snapshot for single-year previews
in 2020–2026. They are not foot-traffic adjustments, annualized rates, or causal models.
Housing applies only to residential burglary; household vehicles apply only to vehicle
theft and auto burglary. Population is a descriptive resident benchmark for selected offenses.
Tracts crossing the study boundary (>0.1% of area), estimates below 100 units, and
missing or high relative margins of error (>50%) are excluded, with coverage reported.
Zero-incident eligible tracts enter the pooled reference. Stabilized ratios use
(observed + prior weight)/(expected + prior weight); the default weight is 5.
