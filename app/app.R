# Long Beach Unsupervised Crime Analytics Dashboard
#
# Run with:
#   shiny::runApp("app")
#
# Data is read from ../data/incidents_geo.parquet, produced by either the
# Python pipeline (src/pipeline.py) or its R port (R/pipeline.R).

source("global.R")
source("mod_eda.R")
source("mod_clustering.R")
source("mod_anomaly.R")

# ---------------------------------------------------------------------------
# Shared sidebar filters (mirrors app.py's sidebar_filters / apply_filters)
# ---------------------------------------------------------------------------

years <- sort(unique(na.omit(INCIDENTS$year)))
categories <- sort(unique(na.omit(INCIDENTS$crime_category)))
offense_categories <- sort(unique(na.omit(INCIDENTS$nibrs_offense_category)))
divisions <- sort(unique(na.omit(INCIDENTS$division)))

app_sidebar <- sidebar(
  title = "Filters",
  width = 280,
  selectInput("year", "Year", choices = years, selected = if (length(years) > 0) years[length(years)] else NULL),
  selectizeInput("categories", "Crime category", choices = categories, selected = categories, multiple = TRUE),
  selectizeInput("offense_categories", "NIBRS offense category", choices = offense_categories, selected = offense_categories, multiple = TRUE),
  selectizeInput("divisions", "Division", choices = divisions, selected = divisions, multiple = TRUE),
  checkboxInput("only_geocoded", "Only accurately geocoded incidents", value = TRUE)
)

ui <- page_navbar(
  title = "Long Beach Unsupervised Crime Analytics Dashboard",
  theme = bs_theme(version = 5, bootswatch = "flatly"),
  sidebar = app_sidebar,
  nav_panel("Data Explorer & EDA", mod_eda_ui("eda")),
  nav_panel("Spatial Clustering", mod_clustering_ui("clustering")),
  nav_panel("Anomaly Detection", mod_anomaly_ui("anomaly")),
  footer = div(
    class = "text-muted small p-2",
    "Data: LBPD Criminal Incident Data (data.longbeach.gov), geocoded via the US Census Bureau geocoder."
  )
)

server <- function(input, output, session) {

  if (nrow(INCIDENTS) == 0) {
    showModal(modalDialog(
      title = "No data available",
      "Run the ingestion pipeline first: Rscript R/pipeline.R",
      easyClose = TRUE
    ))
  }

  filters <- reactive({
    list(
      year = if (length(input$year)) as.integer(input$year) else NULL,
      categories = input$categories,
      offense_categories = input$offense_categories,
      divisions = input$divisions,
      only_geocoded = input$only_geocoded
    )
  })

  filtered_data <- reactive({
    apply_filters(INCIDENTS, filters())
  })

  mod_eda_server("eda", filtered_data, filters)
  mod_clustering_server("clustering", filtered_data)
  mod_anomaly_server("anomaly", filtered_data)
}

shinyApp(ui, server)
