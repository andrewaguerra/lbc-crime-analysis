# Shared setup for the Long Beach Unsupervised Crime Analytics Dashboard.
# Sourced automatically by Shiny before ui.R/server.R (or app.R) runs.

suppressPackageStartupMessages({
  library(shiny)
  library(bslib)
  library(arrow)
  library(dplyr)
  library(tidyr)
  library(lubridate)
  library(leaflet)
  library(leaflet.extras)
  library(plotly)
  library(DT)
  library(jsonlite)
  library(sf)
  library(dbscan)
  library(isotree)
  library(anomalize)
  library(tibbletime)
  library(scales)
})

# Resolve project root robustly whether Shiny is launched from the repo root
# or from inside app/.
.resolve_project_root <- function() {
  candidates <- c(getwd(), dirname(getwd()))
  for (dir in candidates) {
    if (file.exists(file.path(dir, "data", "incidents_geo.parquet"))) return(dir)
  }
  # Fall back: assume this file lives in <root>/app/global.R
  dirname(getwd())
}
PROJECT_ROOT <- .resolve_project_root()

DATA_PATH <- file.path(PROJECT_ROOT, "data", "incidents_geo.parquet")
NEIGHBORHOODS_PATH <- file.path(PROJECT_ROOT, "data", "neighborhoods.geojson")

LONG_BEACH_CENTER <- c(lat = 33.7701, lon = -118.1937)
NAME_FIELD <- "NEIGHBOR_NAME"
UNASSIGNED <- "Unassigned / Outside City"

DAY_ORDER <- c("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# ---------------------------------------------------------------------------
# Data loading (loaded once per R process / worker)
# ---------------------------------------------------------------------------

load_incidents <- function(path = DATA_PATH) {
  if (!file.exists(path)) {
    return(tibble())
  }
  df <- read_parquet(path)
  if (!"year" %in% names(df)) df$year <- NA_integer_
  if (!"month" %in% names(df)) df$month <- NA_integer_
  if (!"day_of_week" %in% names(df)) df$day_of_week <- NA_character_
  df$year <- suppressWarnings(as.integer(df$year))
  df$date_reported <- as.POSIXct(df$date_reported, tz = "UTC")
  df
}

load_neighborhoods_geojson <- function(path = NEIGHBORHOODS_PATH) {
  if (!file.exists(path)) return(NULL)
  jsonlite::fromJSON(path, simplifyVector = FALSE)
}

INCIDENTS <- load_incidents()
NEIGHBORHOODS_GEOJSON <- load_neighborhoods_geojson()
HAS_NEIGHBORHOODS <- !is.null(NEIGHBORHOODS_GEOJSON) && "neighborhood" %in% names(INCIDENTS)

# ---------------------------------------------------------------------------
# Shared filtering
# ---------------------------------------------------------------------------

#' Apply the shared sidebar filters to the incidents data frame.
apply_filters <- function(df, filters) {
  if (nrow(df) == 0) return(df)
  keep <- rep(TRUE, nrow(df))
  if (!is.null(filters$year)) {
    keep <- keep & !is.na(df$year) & df$year == filters$year
  }
  if (!is.null(filters$categories) && length(filters$categories) > 0) {
    keep <- keep & df$crime_category %in% filters$categories
  }
  if (!is.null(filters$offense_categories) && length(filters$offense_categories) > 0) {
    keep <- keep & df$nibrs_offense_category %in% filters$offense_categories
  }
  if (!is.null(filters$divisions) && length(filters$divisions) > 0) {
    keep <- keep & df$division %in% filters$divisions
  }
  if (isTRUE(filters$only_geocoded) && "is_geocoded" %in% names(df)) {
    keep <- keep & df$is_geocoded
  }
  df[keep, , drop = FALSE]
}

fmt_int <- function(x) format(x, big.mark = ",", scientific = FALSE, trim = TRUE)
