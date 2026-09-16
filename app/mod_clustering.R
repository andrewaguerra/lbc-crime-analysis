# Tab 2: Spatial Clustering (DBSCAN / HDBSCAN)
#
# Points are projected to UTM zone 11N (EPSG:32611) so that DBSCAN's `eps`
# is expressed in real meters instead of degrees. Only geocoded incidents
# (is_geocoded == TRUE) are clustered, since fallback rows sit on a
# division centroid and would otherwise form a fake mega-cluster.

CLUSTER_CRS_METRIC <- 32611 # UTM zone 11N, covers Long Beach

mod_clustering_ui <- function(id) {
  ns <- NS(id)
  tagList(
    fluidRow(
      column(
        3,
        card(
          card_header("Clustering parameters"),
          radioButtons(ns("method"), "Method", c("DBSCAN", "HDBSCAN")),
          conditionalPanel(
            condition = sprintf("input['%s'] == 'DBSCAN'", ns("method")),
            sliderInput(ns("eps"), "eps (meters)", min = 20, max = 500, value = 150, step = 10)
          ),
          sliderInput(ns("min_pts"), "minPts", min = 3, max = 50, value = 15),
          conditionalPanel(
            condition = sprintf("input['%s'] == 'HDBSCAN'", ns("method")),
            numericInput(ns("max_points"), "Max points to cluster (subsampled)", value = 15000, min = 1000, max = 100000, step = 1000),
            helpText("HDBSCAN is much slower than DBSCAN on large point sets; incidents are randomly subsampled to this many points for responsiveness.")
          ),
          actionButton(ns("run"), "Run clustering", class = "btn-primary"),
          hr(),
          textOutput(ns("status"))
        )
      ),
      column(
        9,
        card(
          card_header("Cluster map"),
          checkboxInput(ns("show_noise"), "Show noise points", value = FALSE),
          leafletOutput(ns("map"), height = 560)
        )
      )
    ),
    fluidRow(column(
      12,
      card(
        card_header("Cluster summary"),
        DTOutput(ns("summary_table"))
      )
    ))
  )
}

mod_clustering_server <- function(id, filtered_data) {
  moduleServer(id, function(input, output, session) {

    result <- eventReactive(input$run, {
      df <- filtered_data() |> filter(is_geocoded, !is.na(lat), !is.na(lon))
      if (nrow(df) < 5) {
        return(list(error = "Not enough geocoded points to cluster with the current filters."))
      }

      method <- input$method
      subsampled <- FALSE
      if (method == "HDBSCAN" && nrow(df) > input$max_points) {
        set.seed(42)
        df <- df[sample(nrow(df), input$max_points), ]
        subsampled <- TRUE
      }

      pts_sf <- st_as_sf(df, coords = c("lon", "lat"), crs = 4326) |> st_transform(CLUSTER_CRS_METRIC)
      coords <- st_coordinates(pts_sf)

      started <- Sys.time()
      if (method == "DBSCAN") {
        fit <- dbscan::dbscan(coords, eps = input$eps, minPts = input$min_pts)
        cluster_id <- fit$cluster
      } else {
        fit <- dbscan::hdbscan(coords, minPts = input$min_pts)
        cluster_id <- fit$cluster
      }
      elapsed <- as.numeric(difftime(Sys.time(), started, units = "secs"))

      df$cluster <- cluster_id
      list(
        data = df,
        n_clusters = length(setdiff(unique(cluster_id), 0)),
        n_noise = sum(cluster_id == 0),
        n_points = nrow(df),
        elapsed = elapsed,
        subsampled = subsampled,
        method = method
      )
    }, ignoreNULL = FALSE)

    output$status <- renderText({
      res <- result()
      if (is.null(res)) return("Set parameters and click \"Run clustering\".")
      if (!is.null(res$error)) return(res$error)
      msg <- sprintf(
        "%s: %s points, %d clusters, %s noise points (%.1fs)",
        res$method, fmt_int(res$n_points), res$n_clusters, fmt_int(res$n_noise), res$elapsed
      )
      if (isTRUE(res$subsampled)) msg <- paste0(msg, " - subsampled")
      msg
    })

    output$map <- renderLeaflet({
      leaflet() |>
        addTiles() |>
        setView(lng = LONG_BEACH_CENTER[["lon"]], lat = LONG_BEACH_CENTER[["lat"]], zoom = 12)
    })

    observe({
      res <- result()
      proxy <- leafletProxy("map", session = session) |> clearMarkers() |> clearControls()
      if (is.null(res) || !is.null(res$error)) return(invisible(NULL))

      df <- res$data
      if (!isTRUE(input$show_noise)) df <- df |> filter(cluster != 0)
      if (nrow(df) == 0) return(invisible(NULL))

      cluster_ids <- sort(unique(df$cluster[df$cluster != 0]))
      pal <- colorFactor(
        palette = grDevices::colorRampPalette(RColorBrewer::brewer.pal(min(max(length(cluster_ids), 3), 12), "Paired"))(max(length(cluster_ids), 1)),
        domain = cluster_ids
      )

      colors <- ifelse(df$cluster == 0, "#999999", pal(df$cluster))

      proxy |>
        addCircleMarkers(
          data = df, lng = ~lon, lat = ~lat,
          radius = 4, stroke = FALSE, fillOpacity = 0.7, color = colors,
          label = ~sprintf(
            "Cluster %s | %s | %s",
            ifelse(cluster == 0, "noise", cluster), crime_category, nibrs_offense
          )
        )
      if (length(cluster_ids) > 0) {
        proxy |> addLegend(position = "bottomright", pal = pal, values = cluster_ids, title = "Cluster")
      }
    })

    output$summary_table <- renderDT({
      res <- result()
      if (is.null(res) || !is.null(res$error)) return(datatable(tibble(), rownames = FALSE))

      df <- res$data |> filter(cluster != 0)
      if (nrow(df) == 0) return(datatable(tibble(message = "No clusters found - try adjusting parameters."), rownames = FALSE))

      summary_df <- df |>
        group_by(cluster) |>
        summarise(
          size = n(),
          dominant_category = names(sort(table(crime_category), decreasing = TRUE))[1],
          dominant_offense = names(sort(table(nibrs_offense), decreasing = TRUE))[1],
          dominant_neighborhood = if (HAS_NEIGHBORHOODS) names(sort(table(neighborhood), decreasing = TRUE))[1] else NA_character_,
          centroid_lat = mean(lat),
          centroid_lon = mean(lon),
          .groups = "drop"
        ) |>
        arrange(desc(size))

      datatable(summary_df, options = list(pageLength = 10, scrollX = TRUE), rownames = FALSE) |>
        formatRound(c("centroid_lat", "centroid_lon"), 5)
    })

  })
}
