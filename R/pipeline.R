# One-shot pipeline: fetch LBPD data, geocode, assign neighborhoods.
#
# Idempotent by design: rerunning after a successful run re-uses the cached
# CSV (unless --refetch is passed) and only geocodes addresses that are new
# since last run. Neighborhood boundaries are cached to disk and reused
# unless --refresh-neighborhoods is passed.
#
# Usage
# -----
#   Rscript R/pipeline.R                       # fetch (if missing) + geocode + neighborhoods
#   Rscript R/pipeline.R --refetch             # force fresh CSV download
#   Rscript R/pipeline.R --refresh-neighborhoods

suppressPackageStartupMessages({
  library(arrow)
})

.this_dir <- function() {
  args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", args, value = TRUE)
  if (length(file_arg) == 1) {
    return(dirname(normalizePath(sub("^--file=", "", file_arg))))
  }
  "R"
}

source(file.path(.this_dir(), "fetch_data.R"))
source(file.path(.this_dir(), "geocode.R"))
source(file.path(.this_dir(), "neighborhoods.R"))

run_pipeline <- function(refetch = FALSE, refresh_neighborhoods = FALSE) {
  started <- Sys.time()

  message("Step 1/3 - fetch incidents")
  fetch(force = refetch)

  message("Step 2/3 - geocode addresses")
  output <- geocode_run()

  message("Step 3/3 - assign neighborhoods")
  if (refresh_neighborhoods || !file.exists(NEIGHBORHOODS_DEFAULT_GEOJSON)) {
    download_geojson(NEIGHBORHOODS_DEFAULT_GEOJSON)
  }

  df <- read_parquet(output)
  df$neighborhood <- assign_neighborhoods(df, geojson_path = NEIGHBORHOODS_DEFAULT_GEOJSON)
  write_parquet(df, output)

  coverage <- mean(df$neighborhood != UNASSIGNED) * 100
  message(sprintf("Neighborhood coverage: %.1f%%", coverage))

  elapsed <- as.numeric(difftime(Sys.time(), started, units = "secs"))
  message(sprintf("Pipeline complete in %.1fs -> %s", elapsed, output))
  output
}

.invoked_directly <- function(script_name) {
  args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", args, value = TRUE)
  length(file_arg) == 1 && basename(sub("^--file=", "", file_arg)) == script_name
}

if (.invoked_directly("pipeline.R")) {
  args <- commandArgs(trailingOnly = TRUE)
  run_pipeline(
    refetch = "--refetch" %in% args,
    refresh_neighborhoods = "--refresh-neighborhoods" %in% args
  )
}
