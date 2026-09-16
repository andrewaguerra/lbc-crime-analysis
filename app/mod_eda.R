# Tab 1: Data Explorer & EDA
# Raw data validation + temporal patterns, ported from app.py's
# render_kpis / render_charts / build_point_heatmap / build_neighborhood_choropleth.

mod_eda_ui <- function(id) {
  ns <- NS(id)
  tagList(
    fluidRow(
      column(3, wellPanel(h5("Incidents (filtered)"), h3(textOutput(ns("kpi_total"), inline = TRUE)))),
      column(3, wellPanel(h5("YoY change"), h3(textOutput(ns("kpi_yoy"), inline = TRUE)))),
      column(3, wellPanel(h5("Top category"), h3(textOutput(ns("kpi_top_cat"), inline = TRUE)))),
      column(3, wellPanel(h5("Geocoded"), h3(textOutput(ns("kpi_geocoded"), inline = TRUE))))
    ),
    fluidRow(
      column(
        8,
        card(
          card_header("Heatmap"),
          radioButtons(ns("view_mode"), "Style", c("Point density", "By neighborhood"), inline = TRUE),
          leafletOutput(ns("map"), height = 480)
        )
      ),
      column(
        4,
        card(
          card_header("Heatmap tuning (point density)"),
          sliderInput(ns("radius"), "Point radius (px)", 4, 40, 14),
          sliderInput(ns("blur"), "Blur (px)", 2, 40, 18),
          sliderInput(ns("min_opacity"), "Min opacity", 0, 1, 0.3, step = 0.05)
        )
      )
    ),
    fluidRow(
      column(6, card(card_header("Top NIBRS offenses"), plotlyOutput(ns("top_offenses"), height = 380))),
      column(6, card(card_header("Monthly trend"), plotlyOutput(ns("monthly_trend"), height = 380)))
    ),
    fluidRow(
      column(6, card(card_header("Day of week"), plotlyOutput(ns("dow_chart"), height = 300))),
      column(6, card(card_header("Hour x day-of-week"), plotlyOutput(ns("hour_dow_heat"), height = 300)))
    ),
    fluidRow(column(12, card(card_header("Top neighborhoods"), plotlyOutput(ns("top_neighborhoods"), height = 420)))),
    fluidRow(column(
      12,
      card(
        card_header("Data preview (first 500 filtered rows)"),
        DTOutput(ns("data_table"))
      )
    ))
  )
}

mod_eda_server <- function(id, filtered_data, filters) {
  moduleServer(id, function(input, output, session) {

    # KPIs -------------------------------------------------------------
    prev_year_data <- reactive({
      f <- filters()
      if (is.null(f$year)) return(filtered_data()[0, , drop = FALSE])
      apply_filters(INCIDENTS, modifyList(f, list(year = f$year - 1)))
    })

    output$kpi_total <- renderText({
      fmt_int(nrow(filtered_data()))
    })

    output$kpi_yoy <- renderText({
      total <- nrow(filtered_data())
      prev_total <- nrow(prev_year_data())
      if (prev_total == 0) return("n/a")
      pct <- (total - prev_total) / prev_total * 100
      sprintf("%+.1f%%", pct)
    })

    output$kpi_top_cat <- renderText({
      df <- filtered_data()
      if (nrow(df) == 0 || all(is.na(df$crime_category))) return("n/a")
      tbl <- sort(table(df$crime_category), decreasing = TRUE)
      names(tbl)[1]
    })

    output$kpi_geocoded <- renderText({
      df <- filtered_data()
      if (nrow(df) == 0 || !"is_geocoded" %in% names(df)) return("n/a")
      sprintf("%.1f%%", mean(df$is_geocoded) * 100)
    })

    # Map ---------------------------------------------------------------
    output$map <- renderLeaflet({
      leaflet() |>
        addTiles() |>
        setView(lng = LONG_BEACH_CENTER[["lon"]], lat = LONG_BEACH_CENTER[["lat"]], zoom = 12)
    })

    observe({
      df <- filtered_data()
      proxy <- leafletProxy("map", session = session) |> clearHeatmap() |> clearShapes() |> clearControls() |> clearMarkers()

      if (nrow(df) == 0) {
        proxy |> addMarkers(lng = LONG_BEACH_CENTER[["lon"]], lat = LONG_BEACH_CENTER[["lat"]],
                             popup = "No incidents match the current filters.")
        return(invisible(NULL))
      }

      if (input$view_mode == "By neighborhood" && HAS_NEIGHBORHOODS) {
        counts <- df |>
          filter(neighborhood != UNASSIGNED) |>
          count(neighborhood, name = "incident_count")

        if (nrow(counts) == 0) {
          proxy |> addMarkers(lng = LONG_BEACH_CENTER[["lon"]], lat = LONG_BEACH_CENTER[["lat"]],
                               popup = "No incidents match the current filters.")
          return(invisible(NULL))
        }

        max_count <- max(counts$incident_count)
        pal <- colorNumeric(c("#ffffcc", "#fd8d3c", "#800026"), domain = c(0, max_count))

        nb_sf <- st_read(NEIGHBORHOODS_PATH, quiet = TRUE)
        nb_sf$incident_count <- counts$incident_count[match(nb_sf[[NAME_FIELD]], counts$neighborhood)]
        nb_sf$incident_count[is.na(nb_sf$incident_count)] <- 0

        proxy |>
          addPolygons(
            data = nb_sf,
            fillColor = ~pal(incident_count),
            color = "#555555", weight = 1, fillOpacity = 0.75,
            label = ~sprintf("%s: %s incidents", get(NAME_FIELD), fmt_int(incident_count)),
            highlightOptions = highlightOptions(weight = 3, color = "#000000", fillOpacity = 0.9, bringToFront = TRUE)
          ) |>
          addLegend(position = "bottomright", pal = pal, values = nb_sf$incident_count, title = "Incidents")
      } else {
        plot_df <- df |> filter(!is.na(lat), !is.na(lon))
        if (nrow(plot_df) == 0) {
          proxy |> addMarkers(lng = LONG_BEACH_CENTER[["lon"]], lat = LONG_BEACH_CENTER[["lat"]],
                               popup = "No incidents match the current filters.")
          return(invisible(NULL))
        }
        proxy |> addHeatmap(
          data = plot_df, lng = ~lon, lat = ~lat,
          radius = input$radius, blur = input$blur, minOpacity = input$min_opacity, max = 1
        )
      }
    })

    # Secondary charts ----------------------------------------------------
    output$top_offenses <- renderPlotly({
      df <- filtered_data()
      top <- df |> count(nibrs_offense, name = "count", sort = TRUE) |> filter(!is.na(nibrs_offense)) |> head(10)
      if (nrow(top) == 0) return(plotly_empty())
      plot_ly(top, x = ~count, y = ~reorder(nibrs_offense, count), type = "bar", orientation = "h") |>
        layout(yaxis = list(title = ""), xaxis = list(title = "Incidents"), margin = list(l = 10, r = 10, t = 10, b = 10))
    })

    output$monthly_trend <- renderPlotly({
      df <- filtered_data()
      if (nrow(df) == 0) return(plotly_empty())
      monthly <- df |>
        mutate(month_start = floor_date(date_reported, "month")) |>
        count(month_start, name = "count")
      plot_ly(monthly, x = ~month_start, y = ~count, type = "scatter", mode = "lines+markers") |>
        layout(xaxis = list(title = "Month"), yaxis = list(title = "Incidents"), margin = list(l = 10, r = 10, t = 10, b = 10))
    })

    output$dow_chart <- renderPlotly({
      df <- filtered_data()
      if (nrow(df) == 0 || all(is.na(df$day_of_week))) return(plotly_empty())
      dow <- df |>
        count(day_of_week, name = "count") |>
        right_join(tibble(day_of_week = DAY_ORDER), by = "day_of_week") |>
        mutate(count = replace_na(count, 0), day_of_week = factor(day_of_week, levels = DAY_ORDER)) |>
        arrange(day_of_week)
      plot_ly(dow, x = ~day_of_week, y = ~count, type = "bar") |>
        layout(xaxis = list(title = ""), yaxis = list(title = "Incidents"), margin = list(l = 10, r = 10, t = 10, b = 10))
    })

    output$hour_dow_heat <- renderPlotly({
      df <- filtered_data()
      if (nrow(df) == 0 || !"hour" %in% names(df)) return(plotly_empty())
      hd <- df |>
        mutate(
          hour_num = suppressWarnings(as.integer(substr(hour, 1, 2))),
          day_of_week = factor(day_of_week, levels = rev(DAY_ORDER))
        ) |>
        filter(!is.na(hour_num), !is.na(day_of_week)) |>
        count(day_of_week, hour_num)
      if (nrow(hd) == 0) return(plotly_empty())
      mat <- hd |> pivot_wider(names_from = hour_num, values_from = n, values_fill = 0)
      z <- as.matrix(mat[, -1])
      plot_ly(x = as.integer(colnames(z)), y = mat$day_of_week, z = z, type = "heatmap", colors = "YlOrRd") |>
        layout(xaxis = list(title = "Hour of day"), yaxis = list(title = ""), margin = list(l = 10, r = 10, t = 10, b = 10))
    })

    output$top_neighborhoods <- renderPlotly({
      df <- filtered_data()
      if (!HAS_NEIGHBORHOODS || nrow(df) == 0) return(plotly_empty())
      top_n <- df |>
        filter(neighborhood != UNASSIGNED) |>
        count(neighborhood, name = "count", sort = TRUE) |>
        head(15)
      if (nrow(top_n) == 0) return(plotly_empty())
      plot_ly(top_n, x = ~count, y = ~reorder(neighborhood, count), type = "bar", orientation = "h") |>
        layout(yaxis = list(title = ""), xaxis = list(title = "Incidents"), margin = list(l = 10, r = 10, t = 10, b = 10))
    })

    output$data_table <- renderDT({
      df <- filtered_data() |> head(500)
      datatable(df, options = list(scrollX = TRUE, pageLength = 10), rownames = FALSE)
    })

  })
}
