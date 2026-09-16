# Geocode LBPD anonymized addresses to lat/lon coordinates.
#
# Uses the free US Census Bureau batch geocoder
# (https://geocoding.geo.census.gov/geocoder/) which accepts up to ~10,000
# rows per POST and requires no API key.
#
# Results are persisted in a SQLite cache (data/geocode_cache.sqlite, shared
# with the Python pipeline) so that only unseen addresses hit the network on
# subsequent runs.
#
# Usage
# -----
#   Rscript R/geocode.R
#
# Or from another script:
#   source("R/geocode.R")
#   run()

suppressPackageStartupMessages({
  library(httr2)
  library(dplyr)
  library(RSQLite)
  library(DBI)
  library(arrow)
  library(readr)
})

CENSUS_BATCH_URL <- "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
CENSUS_BENCHMARK <- "Public_AR_Current"
BATCH_SIZE <- 5000L  # comfortably under the 10k documented cap
REQUEST_TIMEOUT <- 600  # census can be slow on cold batches

.project_root <- function() {
  args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", args, value = TRUE)
  if (length(file_arg) == 1) {
    script_path <- normalizePath(sub("^--file=", "", file_arg))
    return(dirname(dirname(script_path)))
  }
  normalizePath(".")
}

# NOTE: constants are prefixed GEOCODE_* - see the comment in fetch_data.R
# about why unprefixed names are unsafe when scripts are sourced together.
if (!exists("DATA_DIR")) DATA_DIR <- file.path(.project_root(), "data")
GEOCODE_DEFAULT_INPUT <- file.path(DATA_DIR, "incidents.parquet")
GEOCODE_DEFAULT_OUTPUT <- file.path(DATA_DIR, "incidents_geo.parquet")
GEOCODE_DEFAULT_CACHE <- file.path(DATA_DIR, "geocode_cache.sqlite")

# City centroid used as a fallback for un-geocoded rows and as the map
# center in the Shiny UI.
LONG_BEACH_LAT <- 33.7701
LONG_BEACH_LON <- -118.1937

# Rough centroids per LBPD division for a slightly better fallback than the
# city-wide centroid. Coordinates are eyeballed but placed within each
# division's territory. Must match src/geocode.py exactly.
DIVISION_CENTROIDS <- list(
  NORTH = c(lat = 33.844, lon = -118.171),
  EAST  = c(lat = 33.788, lon = -118.117),
  WEST  = c(lat = 33.796, lon = -118.222),
  SOUTH = c(lat = 33.767, lon = -118.190),
  PORT  = c(lat = 33.755, lon = -118.216)
)

.division_centroid <- function(div) {
  if (!is.na(div) && div %in% names(DIVISION_CENTROIDS)) {
    DIVISION_CENTROIDS[[div]]
  } else {
    c(lat = LONG_BEACH_LAT, lon = LONG_BEACH_LON)
  }
}

# ---------------------------------------------------------------------------
# SQLite cache
# ---------------------------------------------------------------------------

.connect <- function(cache_path) {
  dir.create(dirname(cache_path), recursive = TRUE, showWarnings = FALSE)
  conn <- dbConnect(RSQLite::SQLite(), cache_path)
  dbExecute(conn, "
    CREATE TABLE IF NOT EXISTS geocode_cache (
      address         TEXT PRIMARY KEY,
      lat             REAL,
      lon             REAL,
      match_type      TEXT,
      match_quality   TEXT,
      matched_address TEXT,
      updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
  ")
  conn
}

.load_cache <- function(conn) {
  dbGetQuery(conn, "
    SELECT address, lat, lon, match_type, match_quality, matched_address
    FROM geocode_cache
  ")
}

.upsert <- function(conn, results_df) {
  dbBegin(conn)
  on.exit(tryCatch(dbCommit(conn), error = function(e) NULL), add = TRUE)
  stmt <- "
    INSERT INTO geocode_cache
      (address, lat, lon, match_type, match_quality, matched_address, updated_at)
    VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
    ON CONFLICT(address) DO UPDATE SET
      lat = excluded.lat,
      lon = excluded.lon,
      match_type = excluded.match_type,
      match_quality = excluded.match_quality,
      matched_address = excluded.matched_address,
      updated_at = CURRENT_TIMESTAMP
  "
  dbExecute(conn, stmt, params = list(
    results_df$address,
    results_df$lat,
    results_df$lon,
    results_df$match_type,
    results_df$match_quality,
    results_df$matched_address
  ))
}

# ---------------------------------------------------------------------------
# Census batch geocoding
# ---------------------------------------------------------------------------

#' Return a Census-batch-formatted CSV as a raw connection body.
#' Format is: Unique ID, Street address, City, State, ZIP.
.build_batch_csv <- function(addresses) {
  safe <- gsub('"', "", addresses, fixed = TRUE)
  safe <- gsub(",", "", safe, fixed = TRUE)
  rows <- sprintf('%d,"%s","Long Beach","CA",""', seq_along(addresses) - 1L, safe)
  paste0(paste(rows, collapse = "\n"), "\n")
}

#' Parse the semi-CSV response body returned by the Census geocoder.
.parse_batch_response <- function(text, addresses) {
  # Response columns (per Census documentation):
  #   id, input_address, match_status, match_quality,
  #   matched_address, "lon,lat", tigerlineid, side
  df <- read_csv(
    I(text),
    col_names = c(
      "id", "input", "match_status", "match_quality",
      "matched_address", "coords", "tigerlineid", "side"
    ),
    col_types = cols(.default = col_character()),
    na = character(0),
    show_col_types = FALSE
  )
  df$id <- as.integer(df$id)

  by_id <- setNames(seq_len(nrow(df)), df$id)

  n <- length(addresses)
  out <- data.frame(
    address = addresses,
    lat = NA_real_,
    lon = NA_real_,
    match_type = "Error",
    match_quality = "",
    matched_address = "",
    stringsAsFactors = FALSE
  )

  for (i in seq_len(n)) {
    row_idx <- by_id[[as.character(i - 1L)]]
    if (is.null(row_idx) || is.na(row_idx)) next
    row <- df[row_idx, ]
    coords <- trimws(row$coords %||% "")
    if (nzchar(coords)) {
      parts <- strsplit(coords, ",", fixed = TRUE)[[1]]
      if (length(parts) == 2) {
        lon_v <- suppressWarnings(as.numeric(parts[1]))
        lat_v <- suppressWarnings(as.numeric(parts[2]))
        if (!is.na(lon_v) && !is.na(lat_v)) {
          out$lon[i] <- lon_v
          out$lat[i] <- lat_v
        }
      }
    }
    out$match_type[i] <- row$match_status %||% ""
    out$match_quality[i] <- row$match_quality %||% ""
    out$matched_address[i] <- row$matched_address %||% ""
  }
  out
}

`%||%` <- function(a, b) if (is.null(a) || is.na(a)) b else a

.geocode_batch <- function(addresses) {
  csv_text <- .build_batch_csv(addresses)
  req <- request(CENSUS_BATCH_URL) |>
    req_timeout(REQUEST_TIMEOUT) |>
    req_body_multipart(
      addressFile = curl::form_data(csv_text, type = "text/csv"),
      benchmark = CENSUS_BENCHMARK
    )
  resp <- req_perform(req)
  text <- resp_body_string(resp)
  .parse_batch_response(text, addresses)
}

#' Geocode `addresses`, using the SQLite cache to skip repeats.
geocode_addresses <- function(addresses, cache_path = GEOCODE_DEFAULT_CACHE, batch_size = BATCH_SIZE) {
  conn <- .connect(cache_path)
  on.exit(dbDisconnect(conn), add = TRUE)

  cache <- .load_cache(conn)
  cache_addrs <- cache$address
  to_fetch <- setdiff(addresses, cache_addrs)

  message(sprintf(
    "Cache hits: %s / %s; geocoding %s new addresses",
    format(length(addresses) - length(to_fetch), big.mark = ","),
    format(length(addresses), big.mark = ","),
    format(length(to_fetch), big.mark = ",")
  ))

  if (length(to_fetch) > 0) {
    starts <- seq(1, length(to_fetch), by = batch_size)
    for (start in starts) {
      chunk <- to_fetch[start:min(start + batch_size - 1, length(to_fetch))]
      results <- tryCatch(
        .geocode_batch(chunk),
        error = function(e) {
          message(sprintf(
            "Batch starting at %d failed: %s. Sleeping 30s and retrying once.",
            start, conditionMessage(e)
          ))
          Sys.sleep(30)
          .geocode_batch(chunk)
        }
      )
      .upsert(conn, results)
      message(sprintf(
        "  geocoded %d / %d", min(start + batch_size - 1, length(to_fetch)), length(to_fetch)
      ))
    }
    cache <- .load_cache(conn)
  }

  cache
}

# ---------------------------------------------------------------------------
# Join lat/lon back onto incidents
# ---------------------------------------------------------------------------

enrich_incidents_with_coords <- function(incidents, cache) {
  df <- incidents

  lat_map <- setNames(cache$lat, cache$address)
  lon_map <- setNames(cache$lon, cache$address)
  match_map <- setNames(cache$match_type, cache$address)
  quality_map <- setNames(cache$match_quality, cache$address)

  df$lat <- unname(lat_map[df$anonymizedaddress])
  df$lon <- unname(lon_map[df$anonymizedaddress])
  df$geocode_status <- unname(match_map[df$anonymizedaddress])
  df$geocode_quality <- unname(quality_map[df$anonymizedaddress])

  df$is_geocoded <- !is.na(df$lat) & !is.na(df$lon)

  # Fill remaining nulls with division centroid so map layers can still
  # render them; callers can filter on `is_geocoded`.
  missing <- which(!df$is_geocoded)
  if (length(missing) > 0) {
    centroids <- t(vapply(df$division[missing], .division_centroid, numeric(2)))
    df$lat[missing] <- centroids[, "lat"]
    df$lon[missing] <- centroids[, "lon"]
  }

  df
}

# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

geocode_run <- function(input_path = GEOCODE_DEFAULT_INPUT, output_path = GEOCODE_DEFAULT_OUTPUT,
                         cache_path = GEOCODE_DEFAULT_CACHE, batch_size = BATCH_SIZE) {
  if (!file.exists(input_path)) {
    stop(sprintf(
      "Missing incidents parquet at %s. Run `Rscript R/fetch_data.R` first.",
      input_path
    ))
  }
  incidents <- read_parquet(input_path)
  unique_addresses <- unique(na.omit(incidents$anonymizedaddress))
  message(sprintf(
    "Loaded %s incidents (%s unique addresses)",
    format(nrow(incidents), big.mark = ","),
    format(length(unique_addresses), big.mark = ",")
  ))

  cache <- geocode_addresses(unique_addresses, cache_path = cache_path, batch_size = batch_size)
  enriched <- enrich_incidents_with_coords(incidents, cache)

  coverage <- mean(enriched$is_geocoded) * 100
  message(sprintf(
    "Geocoding coverage: %.1f%% (%s / %s)",
    coverage, format(sum(enriched$is_geocoded), big.mark = ","), format(nrow(enriched), big.mark = ",")
  ))

  dir.create(dirname(output_path), recursive = TRUE, showWarnings = FALSE)
  write_parquet(enriched, output_path)
  message(sprintf("Wrote %s (%.1f MB)", output_path, file.info(output_path)$size / 1e6))
  output_path
}

.invoked_directly <- function(script_name) {
  args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", args, value = TRUE)
  length(file_arg) == 1 && basename(sub("^--file=", "", file_arg)) == script_name
}

if (.invoked_directly("geocode.R")) {
  geocode_run()
}
