"""Streamlit dashboard: Long Beach crime yearly heatmap.

Run with:
    streamlit run app.py
"""

from __future__ import annotations

import json
from pathlib import Path

import branca.colormap as cm
import folium
import pandas as pd
import plotly.express as px
import streamlit as st
from folium.plugins import HeatMap
from streamlit_folium import st_folium

from src.neighborhoods import NAME_FIELD, UNASSIGNED

DATA_PATH = Path(__file__).resolve().parent / "data" / "incidents_geo.parquet"
NEIGHBORHOODS_PATH = (
    Path(__file__).resolve().parent / "data" / "neighborhoods.geojson"
)

LONG_BEACH_CENTER = [33.7701, -118.1937]

DAY_ORDER = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

st.set_page_config(
    page_title="Long Beach Crime Heatmap",
    page_icon=None,
    layout="wide",
)


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------


@st.cache_data(show_spinner="Loading incidents...")
def _load_parquet(path_str: str, mtime: float) -> pd.DataFrame:
    """Cached loader keyed on file path *and* mtime so the cache invalidates
    automatically when the pipeline rewrites the parquet."""
    del mtime  # only used to key the cache
    df = pd.read_parquet(path_str)
    for col in ("year", "month", "day_of_week"):
        if col not in df.columns:
            df[col] = pd.NA
    df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("Int64")
    return df


def load_incidents(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return _load_parquet(str(path), path.stat().st_mtime)


@st.cache_data(show_spinner="Loading neighborhood boundaries...")
def _load_geojson(path_str: str, mtime: float) -> dict | None:
    del mtime  # only used to key the cache
    return json.loads(Path(path_str).read_text())


def load_neighborhoods(path: Path) -> dict | None:
    if not path.exists():
        return None
    return _load_geojson(str(path), path.stat().st_mtime)


def _guard_data(df: pd.DataFrame) -> None:
    if df.empty:
        st.error(
            "No data available. Run the ingestion pipeline first:\n\n"
            "```bash\npython -m src.pipeline\n```"
        )
        st.stop()


# ---------------------------------------------------------------------------
# Sidebar filters
# ---------------------------------------------------------------------------


def sidebar_filters(df: pd.DataFrame, *, neighborhoods_available: bool) -> dict:
    st.sidebar.header("View")
    view_options = ["Point density"]
    if neighborhoods_available:
        view_options.append("By neighborhood")
    view_mode = st.sidebar.radio(
        "Heatmap style",
        view_options,
        help=(
            "Point density blurs raw incident locations. By neighborhood "
            "aggregates incidents into named neighborhood boundaries for "
            "an easier-to-read choropleth."
        ),
    )

    st.sidebar.divider()
    st.sidebar.header("Filters")

    years = sorted(df["year"].dropna().astype(int).unique().tolist())
    default_year = years[-1] if years else None
    year = st.sidebar.selectbox(
        "Year",
        years,
        index=len(years) - 1 if years else 0,
        help="Cluster crimes by this calendar year.",
    )

    categories = sorted(df["crime_category"].dropna().unique().tolist())
    selected_categories = st.sidebar.multiselect(
        "Crime category",
        categories,
        default=categories,
    )

    offense_categories = sorted(
        df["nibrs_offense_category"].dropna().unique().tolist()
    )
    selected_offenses = st.sidebar.multiselect(
        "NIBRS offense category",
        offense_categories,
        default=offense_categories,
    )

    divisions = sorted(df["division"].dropna().unique().tolist())
    selected_divisions = st.sidebar.multiselect(
        "Division",
        divisions,
        default=divisions,
    )

    only_geocoded = st.sidebar.checkbox(
        "Only show accurately geocoded incidents",
        value=True,
        help=(
            "Hide the ~7% of incidents that fell back to a division centroid "
            "because the US Census geocoder could not place them."
        ),
    )

    radius, blur, min_opacity = 14, 18, 0.3
    if view_mode == "Point density":
        st.sidebar.divider()
        st.sidebar.subheader("Heatmap tuning")
        radius = st.sidebar.slider("Point radius (px)", 4, 40, 14)
        blur = st.sidebar.slider("Blur (px)", 2, 40, 18)
        min_opacity = st.sidebar.slider("Min opacity", 0.0, 1.0, 0.3, 0.05)

    return {
        "view_mode": view_mode,
        "year": year,
        "categories": selected_categories,
        "offense_categories": selected_offenses,
        "divisions": selected_divisions,
        "radius": radius,
        "blur": blur,
        "min_opacity": min_opacity,
        "only_geocoded": only_geocoded,
    }


# ---------------------------------------------------------------------------
# Filtering
# ---------------------------------------------------------------------------


def apply_filters(df: pd.DataFrame, filters: dict) -> pd.DataFrame:
    mask = pd.Series(True, index=df.index)
    if filters["year"] is not None:
        mask &= df["year"] == filters["year"]
    if filters["categories"]:
        mask &= df["crime_category"].isin(filters["categories"])
    if filters["offense_categories"]:
        mask &= df["nibrs_offense_category"].isin(
            filters["offense_categories"]
        )
    if filters["divisions"]:
        mask &= df["division"].isin(filters["divisions"])
    return df.loc[mask].copy()


# ---------------------------------------------------------------------------
# Map
# ---------------------------------------------------------------------------


def _new_map() -> folium.Map:
    return folium.Map(
        location=LONG_BEACH_CENTER,
        zoom_start=12,
        # OpenStreetMap tiles are free and require no API key. CartoDB
        # tiles now demand an API key and stamp "API KEY REQUIRED" over
        # the map when accessed anonymously.
        tiles="OpenStreetMap",
    )


def build_point_heatmap(df: pd.DataFrame, filters: dict) -> folium.Map:
    m = _new_map()

    plot_df = df
    if filters["only_geocoded"] and "is_geocoded" in df.columns:
        plot_df = plot_df.loc[plot_df["is_geocoded"]]

    plot_df = plot_df.dropna(subset=["lat", "lon"])

    if plot_df.empty:
        folium.Marker(
            LONG_BEACH_CENTER,
            popup="No incidents match the current filters.",
        ).add_to(m)
        return m

    # Aggregate identical (lat, lon) pairs to a weighted point rather than
    # emitting duplicates; keeps the heatmap honest about density and much
    # faster to render.
    weighted = (
        plot_df.groupby(["lat", "lon"], as_index=False)
        .size()
        .rename(columns={"size": "weight"})
    )

    HeatMap(
        data=weighted[["lat", "lon", "weight"]].values.tolist(),
        radius=filters["radius"],
        blur=filters["blur"],
        min_opacity=filters["min_opacity"],
        max_zoom=13,
    ).add_to(m)

    return m


def build_neighborhood_choropleth(
    df: pd.DataFrame, geojson: dict, filters: dict
) -> folium.Map:
    m = _new_map()

    plot_df = df
    if filters["only_geocoded"] and "is_geocoded" in df.columns:
        plot_df = plot_df.loc[plot_df["is_geocoded"]]
    plot_df = plot_df.loc[plot_df["neighborhood"] != UNASSIGNED]

    counts = plot_df["neighborhood"].value_counts().to_dict()
    max_count = max(counts.values()) if counts else 1

    colormap = cm.LinearColormap(
        colors=["#ffffcc", "#fd8d3c", "#800026"],
        vmin=0,
        vmax=max_count,
    )
    colormap.caption = f"Incidents in {filters['year']}"

    # Embed the count directly into each feature's properties so a single
    # GeoJson layer can drive both fill color and the hover tooltip.
    enriched = json.loads(json.dumps(geojson))  # cheap deep copy
    for feat in enriched["features"]:
        name = feat["properties"].get(NAME_FIELD) or UNASSIGNED
        feat["properties"]["incident_count"] = counts.get(name, 0)

    if not counts:
        folium.Marker(
            LONG_BEACH_CENTER,
            popup="No incidents match the current filters.",
        ).add_to(m)
        return m

    folium.GeoJson(
        enriched,
        name="Neighborhoods",
        style_function=lambda feat: {
            "fillColor": colormap(feat["properties"]["incident_count"]),
            "color": "#555555",
            "weight": 1,
            "fillOpacity": 0.75,
        },
        highlight_function=lambda feat: {
            "weight": 3,
            "color": "#000000",
            "fillOpacity": 0.9,
        },
        tooltip=folium.GeoJsonTooltip(
            fields=[NAME_FIELD, "incident_count"],
            aliases=["Neighborhood", "Incidents"],
            sticky=True,
        ),
    ).add_to(m)
    colormap.add_to(m)

    return m


# ---------------------------------------------------------------------------
# KPIs and secondary charts
# ---------------------------------------------------------------------------


def render_kpis(
    df_year: pd.DataFrame,
    df_prev_year: pd.DataFrame,
    year: int | None,
) -> None:
    col1, col2, col3, col4 = st.columns(4)
    total = len(df_year)
    prev_total = len(df_prev_year)
    delta = total - prev_total
    delta_pct = (delta / prev_total * 100) if prev_total else 0.0
    coverage = (
        df_year["is_geocoded"].mean() * 100
        if "is_geocoded" in df_year.columns and len(df_year)
        else 0.0
    )
    top_cat = (
        df_year["crime_category"].mode().iat[0]
        if len(df_year) and df_year["crime_category"].notna().any()
        else "n/a"
    )

    col1.metric(
        f"Incidents in {year}",
        f"{total:,}",
        delta=f"{delta:+,} vs {year - 1 if year else ''}"
        if year is not None
        else None,
    )
    col2.metric("YoY change", f"{delta_pct:+.1f}%" if prev_total else "n/a")
    col3.metric("Top category", top_cat)
    col4.metric("Geocoded", f"{coverage:.1f}%")


def render_charts(df: pd.DataFrame, *, show_neighborhoods: bool = False) -> None:
    left, right = st.columns(2)

    with left:
        st.subheader("Top NIBRS offenses")
        top = (
            df["nibrs_offense"]
            .value_counts()
            .head(10)
            .rename_axis("offense")
            .reset_index(name="count")
        )
        if top.empty:
            st.info("No offenses to summarize.")
        else:
            fig = px.bar(
                top,
                x="count",
                y="offense",
                orientation="h",
                labels={"offense": "", "count": "Incidents"},
            )
            fig.update_layout(
                yaxis={"categoryorder": "total ascending"},
                margin=dict(l=0, r=0, t=10, b=0),
                height=380,
            )
            st.plotly_chart(fig, use_container_width=True)

    with right:
        st.subheader("Monthly trend")
        if df.empty:
            st.info("No incidents to plot.")
        else:
            monthly = (
                df.assign(
                    month_start=df["date_reported"].dt.to_period("M").dt.to_timestamp()
                )
                .groupby("month_start")
                .size()
                .reset_index(name="count")
            )
            fig = px.line(
                monthly,
                x="month_start",
                y="count",
                markers=True,
                labels={"month_start": "Month", "count": "Incidents"},
            )
            fig.update_layout(
                margin=dict(l=0, r=0, t=10, b=0),
                height=380,
            )
            st.plotly_chart(fig, use_container_width=True)

    st.subheader("Day of week")
    if df.empty or df["day_of_week"].isna().all():
        st.info("No day-of-week data.")
    else:
        dow = (
            df["day_of_week"]
            .value_counts()
            .reindex(DAY_ORDER)
            .fillna(0)
            .astype(int)
            .rename_axis("day")
            .reset_index(name="count")
        )
        fig = px.bar(
            dow,
            x="day",
            y="count",
            labels={"day": "", "count": "Incidents"},
        )
        fig.update_layout(
            margin=dict(l=0, r=0, t=10, b=0),
            height=280,
        )
        st.plotly_chart(fig, use_container_width=True)

    if show_neighborhoods:
        st.subheader("Top neighborhoods")
        top_n = (
            df.loc[df["neighborhood"] != UNASSIGNED, "neighborhood"]
            .value_counts()
            .head(15)
            .rename_axis("neighborhood")
            .reset_index(name="count")
        )
        if top_n.empty:
            st.info("No neighborhood-assigned incidents to summarize.")
        else:
            fig = px.bar(
                top_n,
                x="count",
                y="neighborhood",
                orientation="h",
                labels={"neighborhood": "", "count": "Incidents"},
            )
            fig.update_layout(
                yaxis={"categoryorder": "total ascending"},
                margin=dict(l=0, r=0, t=10, b=0),
                height=420,
            )
            st.plotly_chart(fig, use_container_width=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> None:
    st.title("Long Beach Crime Heatmap")
    st.caption(
        "Data: [LBPD Criminal Incident Data]"
        "(https://data.longbeach.gov/explore/dataset/lbpd-criminal-incident-data/) "
        "geocoded via the US Census Bureau geocoder."
    )

    df = load_incidents(DATA_PATH)
    _guard_data(df)

    neighborhoods_geojson = load_neighborhoods(NEIGHBORHOODS_PATH)
    has_neighborhoods = (
        neighborhoods_geojson is not None and "neighborhood" in df.columns
    )

    filters = sidebar_filters(df, neighborhoods_available=has_neighborhoods)
    filtered = apply_filters(df, filters)

    prev_year = (filters["year"] - 1) if filters["year"] is not None else None
    prev_filtered = (
        apply_filters(df, {**filters, "year": prev_year})
        if prev_year is not None
        else filtered.iloc[0:0]
    )

    render_kpis(filtered, prev_filtered, filters["year"])

    st.subheader(f"Heatmap - {filters['year']} ({filters['view_mode']})")
    if filters["view_mode"] == "By neighborhood" and has_neighborhoods:
        map_obj = build_neighborhood_choropleth(
            filtered, neighborhoods_geojson, filters
        )
    else:
        map_obj = build_point_heatmap(filtered, filters)

    st_folium(
        map_obj,
        width=None,
        height=560,
        returned_objects=[],
    )

    st.divider()
    render_charts(filtered, show_neighborhoods=has_neighborhoods)

    with st.expander("Data preview"):
        st.dataframe(
            filtered.head(500),
            use_container_width=True,
            hide_index=True,
        )


if __name__ == "__main__":
    main()
