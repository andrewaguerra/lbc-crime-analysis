# Fetch LBPD Criminal Incident Data from the Long Beach Opendatasoft portal.
#
# The Opendatasoft records endpoint caps offset + limit at 10,000, but the
# sibling "exports" endpoint streams the full dataset in a single HTTP call.
# We use exports/csv because it is the least brittle way to grab all ~108k
# rows and keeps memory usage low via streaming.
#
# Usage
# -----
#   Rscript R/fetch_data.R                # writes data/incidents.parquet
#   Rscript R/fetch_data.R --force        # ignore cached CSV, refetch
#
# Or from another script:
#   source("R/fetch_data.R")
#   fetch()

suppressPackageStartupMessages({
  library(httr2)
  library(readr)
  library(dplyr)
  library(lubridate)
  library(arrow)
})

DATASET_ID <- "lbpd-criminal-incident-data"
EXPORT_URL <- sprintf(
  "https://data.longbeach.gov/api/explore/v2.1/catalog/datasets/%s/exports/csv",
  DATASET_ID
)

# Resolve data dir relative to the project root regardless of cwd when run
# via Rscript R/fetch_data.R or sourced from R/pipeline.R.
.project_root <- function() {
  args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", args, value = TRUE)
  if (length(file_arg) == 1) {
    script_path <- normalizePath(sub("^--file=", "", file_arg))
    return(dirname(dirname(script_path)))
  }
  normalizePath(".")
}

# NOTE: constants are prefixed per-module (FETCH_*, GEOCODE_*, ...) because
# R/pipeline.R sources fetch_data.R, geocode.R, and neighborhoods.R into the
# same global environment - unprefixed names like DEFAULT_OUTPUT would
# collide across files and silently point functions at the wrong path.
DATA_DIR <- file.path(.project_root(), "data")
FETCH_DEFAULT_RAW_CSV <- file.path(DATA_DIR, "incidents_raw.csv")
FETCH_DEFAULT_OUTPUT <- file.path(DATA_DIR, "incidents.parquet")

# Columns we expect from the API. Verified via metadata endpoint.
EXPECTED_COLUMNS <- c(
  "id",
  "date_reported",
  "hour",
  "reporting_district",
  "beat",
  "division",
  "ucr_code",
  "crime_category",
  "nibrs_offense",
  "nibrs_offense_category",
  "offense_location",
  "anonymizedaddress"
)

#' Stream the LBPD CSV export to `dest` and return the path.
download_csv <- function(dest, timeout = 300) {
  dir.create(dirname(dest), recursive = TRUE, showWarnings = FALSE)
  tmp <- paste0(dest, ".part")

  message(sprintf("Downloading %s -> %s", EXPORT_URL, dest))
  started <- Sys.time()

  req <- request(EXPORT_URL) |> req_timeout(timeout)
  resp <- req_perform(req, path = tmp)
  file.rename(tmp, dest)

  elapsed <- as.numeric(difftime(Sys.time(), started, units = "secs"))
  size_mb <- file.info(dest)$size / 1e6
  message(sprintf("Downloaded %.1f MB in %.1fs", size_mb, elapsed))
  dest
}

#' Read the LBPD CSV into a well-typed data frame.
load_csv_to_frame <- function(csv_path) {
  # The export uses ';' as the delimiter (Opendatasoft default).
  df <- read_delim(
    csv_path,
    delim = ";",
    col_types = cols(
      id = col_character(),
      date_reported = col_datetime(),
      hour = col_character(),
      reporting_district = col_character(),
      beat = col_double(),
      division = col_character(),
      ucr_code = col_character(),
      crime_category = col_character(),
      nibrs_offense = col_character(),
      nibrs_offense_category = col_character(),
      offense_location = col_character(),
      anonymizedaddress = col_character(),
      .default = col_guess()
    ),
    progress = FALSE
  )

  missing <- setdiff(EXPECTED_COLUMNS, names(df))
  if (length(missing) > 0) {
    stop(sprintf(
      "Unexpected schema; missing columns: %s. Got: %s",
      paste(missing, collapse = ", "),
      paste(names(df), collapse = ", ")
    ))
  }

  df <- df |>
    mutate(
      beat = suppressWarnings(as.integer(beat)),
      # The upstream feed mixes casings for `division` (e.g. "EAST" and
      # "East"). Normalize to uppercase so downstream filters/joins don't
      # split the same division into duplicate buckets.
      division = toupper(division),
      year = as.integer(year(date_reported)),
      month = as.integer(month(date_reported)),
      day_of_week = wday(date_reported, label = TRUE, abbr = FALSE) |> as.character()
    )

  df
}

write_parquet_file <- function(df, output) {
  dir.create(dirname(output), recursive = TRUE, showWarnings = FALSE)
  write_parquet(df, output)
  output
}

#' End-to-end: download CSV if needed, write typed parquet, return path.
fetch <- function(output = FETCH_DEFAULT_OUTPUT, raw_csv = FETCH_DEFAULT_RAW_CSV, force = FALSE) {
  if (force || !file.exists(raw_csv)) {
    download_csv(raw_csv)
  } else {
    message(sprintf("Reusing cached CSV at %s (pass --force to refetch)", raw_csv))
  }

  df <- load_csv_to_frame(raw_csv)
  message(sprintf("Loaded %s incidents", format(nrow(df), big.mark = ",")))
  message(sprintf(
    "Date range: %s -> %s",
    as.Date(min(df$date_reported, na.rm = TRUE)),
    as.Date(max(df$date_reported, na.rm = TRUE))
  ))

  path <- write_parquet_file(df, output)
  message(sprintf("Wrote %s (%.1f MB)", path, file.info(path)$size / 1e6))
  path
}

.cli_fetch <- function() {
  args <- commandArgs(trailingOnly = TRUE)
  force <- "--force" %in% args
  fetch(force = force)
}

.invoked_directly <- function(script_name) {
  args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", args, value = TRUE)
  length(file_arg) == 1 && basename(sub("^--file=", "", file_arg)) == script_name
}

if (.invoked_directly("fetch_data.R")) {
  .cli_fetch()
}
