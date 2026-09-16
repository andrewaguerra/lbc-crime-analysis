# Install R package dependencies for the Long Beach crime analytics
# pipeline (R/) and Shiny dashboard (app/).
#
# Usage:
#   Rscript setup.R

repos <- "https://cloud.r-project.org"

required_pkgs <- c(
  # Pipeline (fetch / geocode / neighborhoods)
  "httr2",          # HTTP client for CSV export + Census + ArcGIS
  "readr",          # fast delimited file reading
  "dplyr",          # data manipulation
  "tidyr",          # data reshaping
  "stringr",        # string helpers
  "lubridate",      # date handling
  "purrr",          # functional iteration helpers
  "arrow",          # parquet read/write
  "RSQLite",        # geocode cache
  "DBI",            # database interface used with RSQLite
  "sf",             # spatial point-in-polygon joins
  "jsonlite",       # GeoJSON / JSON parsing

  # Shiny app
  "shiny",          # app framework
  "bslib",          # Bootstrap theming + page_navbar layout
  "leaflet",        # interactive maps
  "leaflet.extras", # addHeatmap()
  "plotly",         # interactive charts
  "DT",             # data tables

  # Analytics tabs
  "dbscan",         # DBSCAN + HDBSCAN
  "isotree",        # isolation forest
  "anomalize",      # time-series anomaly detection
  "tibbletime",     # anomalize dependency (tbl_time)
  "timetk"          # time-series feature/plotting helpers
)

installed <- rownames(installed.packages())
missing_pkgs <- setdiff(required_pkgs, installed)

if (length(missing_pkgs) == 0) {
  message("All required packages are already installed.")
} else {
  message("Installing missing packages: ", paste(missing_pkgs, collapse = ", "))
  install.packages(missing_pkgs, repos = repos)
}

# anomalize is no longer on CRAN in some R version combinations; fall back
# to the business-science r-universe mirror if the CRAN install failed.
if (!requireNamespace("anomalize", quietly = TRUE)) {
  message("Falling back to r-universe for 'anomalize'...")
  install.packages(
    "anomalize",
    repos = c(
      "https://business-science.r-universe.dev",
      "https://cloud.r-project.org"
    )
  )
}

message("Done.")
