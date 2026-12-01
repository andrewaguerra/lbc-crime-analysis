# Data acquisition status — October 31, 2026

- LBPD incident export refreshed: 112,339 source rows; earliest 2023-01-01, latest 2026-10-10.
- Geocoding: 185 newly encountered eligible address strings submitted across two Census
  batches; other addresses reused the local cache. Final unique-record coverage is
  103,097 of 111,597. No inferred division/neighborhood centroids enter the prepared output.
- Historical DOJ citywide totals and LBPD district PDFs remain available, but neither
  contains the individual locations required for incident-level historical clustering.
- The official LBPD historical archive explicitly directs specific data requests to its
  PRA portal: https://longbeachcapd.govqa.us/WEBAPP/_rs/supporthome.aspx
- No public 1990–2019 LBPD incident-location extract was obtained in the sources searched.
  This is not proof that the records do not exist. The published ArcGIS crime service
  describes recent coverage, not a multi-decade archive. LAPD and LASD datasets are not
  substitutes for Long Beach Police Department coverage.
- A historical request is drafted in historical-records-request.md; it has not been sent.
- Historical foot-traffic exposure is still missing. No exposure-adjusted historical
  results or causal police-budget effects are claimed.

Sources: https://www.longbeach.gov/police/crime-info/crime-statistics/crime-statistics-archive/
https://data.longbeach.gov/explore/dataset/lbpd-criminal-incident-data/
https://services6.arcgis.com/yCArG7wGXGyWLqav/ArcGIS/rest/services/Police_Crime_Mapping/FeatureServer
https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html
