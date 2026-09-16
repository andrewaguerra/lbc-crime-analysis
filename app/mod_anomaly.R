# Tab 3: Anomaly Detection
#   (a) Time-series anomalies on daily incident counts via `anomalize`
#       (STL decomposition + GESD/IQR remainder testing).
#   (b) Point-level anomalies via Isolation Forest (`isotree`) on
#       hour / day-of-week / lat / lon / crime_category features.

mod_anomaly_ui <- function(id) {
  ns <- NS(id)
  tagList(
    tabsetPanel(
      tabPanel(
        "Time-series anomalies (anomalize)",
        br(),
        fluidRow(
          column(
            3,
            card(
              card_header("Parameters"),
              selectInput(ns("ts_group"), "Aggregate by", c("Overall" = "overall", "Crime category" = "crime_category", "Division" = "division")),
              uiOutput(ns("ts_group_value_ui")),
              selectInput(ns("ts_method"), "Anomaly test", c("GESD" = "gesd", "IQR" = "iqr")),
              sliderInput(ns("ts_alpha"), "Alpha (sensitivity)", min = 0.01, max = 0.5, value = 0.05, step = 0.01),
              sliderInput(ns("ts_max_anoms"), "Max anomaly fraction", min = 0.01, max = 0.5, value = 0.2, step = 0.01)
            )
          ),
          column(
            9,
            card(
              card_header("Daily incident counts with flagged anomalies"),
              plotlyOutput(ns("ts_plot"), height = 460)
            )
          )
        ),
        fluidRow(column(
          12,
          card(
            card_header("Flagged anomalous days"),
            DTOutput(ns("ts_table"))
          )
        ))
      ),
      tabPanel(
        "Point anomalies (Isolation Forest)",
        br(),
        fluidRow(
          column(
            3,
            card(
              card_header("Parameters"),
              sliderInput(ns("if_contamination"), "Expected anomaly fraction", min = 0.005, max = 0.15, value = 0.02, step = 0.005),
              sliderInput(ns("if_ntrees"), "Number of trees", min = 50, max = 500, value = 200, step = 50),
              actionButton(ns("if_run"), "Score incidents", class = "btn-primary"),
              hr(),
              textOutput(ns("if_status"))
            )
          ),
          column(
            9,
            card(
              card_header("Flagged incidents"),
              leafletOutput(ns("if_map"), height = 460)
            )
          )
        ),
        fluidRow(column(
          12,
          card(
            card_header("Top anomalous incidents"),
            DTOutput(ns("if_table"))
          )
        ))
      )
    )
  )
}

mod_anomaly_server <- function(id, filtered_data) {
  moduleServer(id, function(input, output, session) {

    # -- Time-series anomalies -------------------------------------------

    output$ts_group_value_ui <- renderUI({
      ns <- session$ns
      if (input$ts_group == "overall") return(NULL)
      choices <- sort(unique(na.omit(filtered_data()[[input$ts_group]])))
      selectInput(ns("ts_group_value"), "Value", choices, selected = choices[1])
    })

    ts_daily <- reactive({
      df <- filtered_data()
      req(nrow(df) > 0)
      if (input$ts_group != "overall") {
        req(input$ts_group_value)
        df <- df[df[[input$ts_group]] == input$ts_group_value, , drop = FALSE]
      }
      daily <- df |>
        mutate(date = as.Date(date_reported)) |>
        count(date, name = "count") |>
        arrange(date)
      req(nrow(daily) >= 14)
      # Fill any missing calendar days with 0 so STL sees a regular series.
      full_range <- tibble(date = seq(min(daily$date), max(daily$date), by = "day"))
      full_range |> left_join(daily, by = "date") |> mutate(count = replace_na(count, 0))
    })

    ts_result <- reactive({
      daily <- ts_daily()
      decomposed <- daily |>
        time_decompose(count, method = "stl", frequency = "auto", trend = "auto", message = FALSE) |>
        anomalize(remainder, method = input$ts_method, alpha = input$ts_alpha, max_anoms = input$ts_max_anoms) |>
        time_recompose()
      decomposed
    })

    output$ts_plot <- renderPlotly({
      res <- tryCatch(ts_result(), error = function(e) NULL)
      if (is.null(res)) return(plotly_empty())

      p <- plot_ly(res, x = ~date, y = ~observed, type = "scatter", mode = "lines", name = "Daily incidents",
                    line = list(color = "#4c78a8")) |>
        add_ribbons(x = ~date, ymin = ~recomposed_l1, ymax = ~recomposed_l2, name = "Expected range",
                    fillcolor = "rgba(76,120,168,0.15)", line = list(width = 0))

      anoms <- res |> filter(anomaly == "Yes")
      if (nrow(anoms) > 0) {
        p <- p |> add_markers(data = anoms, x = ~date, y = ~observed, name = "Anomaly",
                               marker = list(color = "#e45756", size = 9, symbol = "diamond"))
      }
      p |> layout(xaxis = list(title = "Date"), yaxis = list(title = "Incidents"), margin = list(l = 10, r = 10, t = 10, b = 10))
    })

    output$ts_table <- renderDT({
      res <- tryCatch(ts_result(), error = function(e) NULL)
      if (is.null(res)) return(datatable(tibble(), rownames = FALSE))
      tbl <- res |>
        filter(anomaly == "Yes") |>
        select(date, observed, expected_lo = recomposed_l1, expected_hi = recomposed_l2) |>
        arrange(desc(date))
      datatable(tbl, options = list(pageLength = 10), rownames = FALSE) |>
        formatRound(c("expected_lo", "expected_hi"), 1)
    })

    # -- Isolation forest point anomalies ----------------------------------

    if_result <- eventReactive(input$if_run, {
      df <- filtered_data() |> filter(!is.na(lat), !is.na(lon))
      req(nrow(df) > 20)

      feat <- df |>
        transmute(
          hour_num = suppressWarnings(as.integer(substr(hour, 1, 2))),
          dow_num = as.integer(factor(day_of_week, levels = DAY_ORDER)),
          lat = lat,
          lon = lon,
          crime_category = factor(crime_category)
        ) |>
        mutate(hour_num = replace_na(hour_num, -1), dow_num = replace_na(dow_num, -1))

      model <- isolation.forest(
        feat, ntrees = input$if_ntrees, ndim = 1,
        sample_size = min(nrow(feat), 10000), categ_cols = "crime_category"
      )
      scores <- predict(model, feat)

      df$anomaly_score <- scores
      threshold <- quantile(scores, probs = 1 - input$if_contamination, na.rm = TRUE)
      df$is_anomaly <- scores >= threshold

      list(data = df, threshold = threshold, n_flagged = sum(df$is_anomaly))
    })

    output$if_status <- renderText({
      res <- if_result()
      if (is.null(res)) return("Set parameters and click \"Score incidents\".")
      sprintf("Flagged %s of %s incidents (score threshold %.3f)", fmt_int(res$n_flagged), fmt_int(nrow(res$data)), res$threshold)
    })

    output$if_map <- renderLeaflet({
      leaflet() |>
        addTiles() |>
        setView(lng = LONG_BEACH_CENTER[["lon"]], lat = LONG_BEACH_CENTER[["lat"]], zoom = 12)
    })

    observe({
      res <- if_result()
      proxy <- leafletProxy("if_map", session = session) |> clearMarkers()
      if (is.null(res)) return(invisible(NULL))
      flagged <- res$data |> filter(is_anomaly)
      if (nrow(flagged) == 0) return(invisible(NULL))
      proxy |> addCircleMarkers(
        data = flagged, lng = ~lon, lat = ~lat,
        radius = 5, color = "#e45756", stroke = FALSE, fillOpacity = 0.75,
        label = ~sprintf("%s | %s | score %.3f", crime_category, nibrs_offense, anomaly_score)
      )
    })

    output$if_table <- renderDT({
      res <- if_result()
      if (is.null(res)) return(datatable(tibble(), rownames = FALSE))
      tbl <- res$data |>
        filter(is_anomaly) |>
        select(date_reported, hour, division, crime_category, nibrs_offense, neighborhood, anomaly_score) |>
        arrange(desc(anomaly_score)) |>
        head(200)
      datatable(tbl, options = list(pageLength = 10, scrollX = TRUE), rownames = FALSE) |>
        formatRound("anomaly_score", 4)
    })

  })
}
