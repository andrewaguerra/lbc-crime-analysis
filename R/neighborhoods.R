# Long Beach neighborhood boundaries + point-in-polygon assignment.
#
# Boundary source: the City of Long Beach's official (if slightly dated,
# pre-2021-redistricting) "Neighborhoods" layer, published as an ArcGIS
# FeatureServer with no API key required:
#
#   https://services6.arcgis.com/yCArG7wGXGyWLqav/arcgis/rest/services/Neighborhoods/FeatureServer
#
# The layer has 126 polygon features covering ~123 distinct neighborhood
# names (a few neighborhoods are split into multiple polygons). All features
# fit in a single query, so no pagination is needed.
#
# Usage
# -----
#   Rscript R/neighborhoods.R              # writes data/neighborhoods.geojson

suppressPackageStartupMessages({
  library(httr2)
  library(sf)
  library(dplyr)
})

FEATURE_SERVER_QUERY_URL <- paste0(
  "https://services6.arcgis.com/yCArG7wGXGyWLqav/arcgis/rest/services/",
  "Neighborhoods/FeatureServer/0/query"
)

.project_root <- function() {
  args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", args, value = TRUE)
  if (length(file_arg) == 1) {
    script_path <- normalizePath(sub("^--file=", "", file_arg))
    return(dirname(dirname(script_path)))
  }
  normalizePath(".")
}

# NOTE: constants are prefixed NEIGHBORHOODS_* - see the comment in
# fetch_data.R about why unprefixed names are unsafe when scripts are
# sourced together.
if (!exists("DATA_DIR")) DATA_DIR <- file.path(.project_root(), "data")
NEIGHBORHOODS_DEFAULT_GEOJSON <- file.path(DATA_DIR, "neighborhoods.geojson")

NAME_FIELD <- "NEIGHBOR_NAME"
UNASSIGNED <- "Unassigned / Outside City"

#' Fetch the full neighborhoods layer as GeoJSON and cache it to disk.
download_geojson <- function(dest = NEIGHBORHOODS_DEFAULT_GEOJSON, timeout = 60) {
  message(sprintf("Fetching neighborhood boundaries -> %s", dest))
  req <- request(FEATURE_SERVER_QUERY_URL) |>
    req_url_query(
      `where` = "1=1",
      outFields = sprintf("OBJECTID,%s", NAME_FIELD),
      outSR = "4326",
      f = "geojson",
      resultRecordCount = "2000"
    ) |>
    req_timeout(timeout)
  resp <- req_perform(req)
  data <- resp_body_json(resp, simplifyVector = FALSE)

  features <- data$features
  if (is.null(features) || length(features) == 0) {
    stop("No features returned from ArcGIS FeatureServer.")
  }
  if (isTRUE(data$properties$exceededTransferLimit)) {
    stop(sprintf(
      "Server-side pagination needed but not implemented (got %d features).",
      length(features)
    ))
  }

  dir.create(dirname(dest), recursive = TRUE, showWarnings = FALSE)
  writeLines(resp_body_string(resp), dest)
  message(sprintf("Wrote %d neighborhood features to %s", length(features), dest))
  dest
}

load_neighborhoods_sf <- function(path = NEIGHBORHOODS_DEFAULT_GEOJSON, refresh = FALSE) {
  if (refresh || !file.exists(path)) {
    download_geojson(path)
  }
  st_read(path, quiet = TRUE)
}

#' Assign a neighborhood name to each row of `df` via point-in-polygon
#' lookup on (lat_col, lon_col). Rows where `only_geocoded_col` is FALSE
#' (i.e. fell back to a division centroid) are labeled UNASSIGNED rather
#' than spatially joined, since their coordinates are not real locations.
assign_neighborhoods <- function(df, lat_col = "lat", lon_col = "lon",
                                  geojson_path = NEIGHBORHOODS_DEFAULT_GEOJSON,
                                  only_geocoded_col = "is_geocoded") {
  nb <- load_neighborhoods_sf(geojson_path)

  result <- rep(UNASSIGNED, nrow(df))

  mask <- !is.na(df[[lat_col]]) & !is.na(df[[lon_col]])
  if (!is.null(only_geocoded_col) && only_geocoded_col %in% names(df)) {
    mask <- mask & as.logical(df[[only_geocoded_col]])
  }

  if (any(mask)) {
    idx <- which(mask)
    pts <- st_as_sf(
      data.frame(row = idx, lon = df[[lon_col]][idx], lat = df[[lat_col]][idx]),
      coords = c("lon", "lat"),
      crs = 4326
    )
    joined <- st_join(pts, nb[, NAME_FIELD], join = st_intersects, left = TRUE)
    # If a point falls in >1 overlapping polygon, keep the first match per row.
    joined <- joined[!duplicated(joined$row), ]
    names_by_row <- setNames(joined[[NAME_FIELD]], joined$row)
    matched <- unname(names_by_row[as.character(idx)])
    matched[is.na(matched)] <- UNASSIGNED
    result[idx] <- matched
  }

  result
}

.invoked_directly <- function(script_name) {
  args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", args, value = TRUE)
  length(file_arg) == 1 && basename(sub("^--file=", "", file_arg)) == script_name
}

.cli_neighborhoods <- function() {
  args <- commandArgs(trailingOnly = TRUE)
  refresh <- "--refresh" %in% args
  if (refresh || !file.exists(NEIGHBORHOODS_DEFAULT_GEOJSON)) {
    download_geojson(NEIGHBORHOODS_DEFAULT_GEOJSON)
  } else {
    message(sprintf("Already cached at %s (pass --refresh to redownload)", NEIGHBORHOODS_DEFAULT_GEOJSON))
  }
}

if (.invoked_directly("neighborhoods.R")) {
  .cli_neighborhoods()
}
