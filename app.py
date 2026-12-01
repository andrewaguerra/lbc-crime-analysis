"""Local lbc analytics website. Run: streamlit run app.py."""
from pathlib import Path
import json
import hashlib
import folium
import pandas as pd
import streamlit as st
from src.hotspots import DECADES, COLORS, PROPERTY, VIOLENT, normalize, exposure_frame, analyze, bounds, assign_cells
from src.map_views import geography, new_map, neighborhood_layer, cluster_layer, census_layer, distance_layer, district_layer, street_layer, readable_popup
from src.spatial_clusters import analyze_distance
from src.exposure import METHODS, load_exposure, analyze_census
from src.neighborhoods import assign_neighborhoods
from streamlit_folium import st_folium

ROOT = Path(__file__).parent
st.set_page_config(page_title="lbc analytics", page_icon="◈", layout="wide")
st.markdown("""<style>
.stApp {background:#171024;color:#eee6ff} [data-testid="stSidebar"] {background:#241735}
h1 {font-size:2.6rem!important;letter-spacing:-.045em;color:#e0caff!important}
h2,h3 {color:#e0caff!important} [data-testid="stMetric"] {background:#2a1b3d;border:1px solid #4a3565;border-radius:12px;padding:16px}
.stCaption {color:#c2afd7!important} .eyebrow{color:#b99bff;letter-spacing:.18em;font-size:11px}
button[kind="primary"],button[kind="primary"] p{color:#21122e!important}
.block-container{padding-top:2rem} [data-testid="stMetricValue"]{font-size:1.65rem}
@media(max-width:1100px){[data-testid="stMetricValue"]{font-size:1.35rem}}
</style>""",unsafe_allow_html=True)
st.markdown('<div class="eyebrow">LONG BEACH / SPATIAL RESEARCH</div>',unsafe_allow_html=True)
st.title("lbc analytics")
st.caption("A clearer view of how reported crime changes across Long Beach.")

from src.case_study import PAGES, render
page=st.radio('Case study',PAGES,horizontal=True,key='case_page',label_visibility='collapsed')
if page!='Explore the map':
    render(page)
    st.stop()

@st.cache_data
def local_data(mtime):
    return normalize(pd.read_parquet(ROOT/"data/incidents_geo.parquet"))

@st.cache_data
def load_geography():
    return geography()

@st.cache_data
def attach_neighborhoods(frame):
    if 'neighborhood' not in frame:
        frame=frame.copy();frame['neighborhood']=assign_neighborhoods(frame)
    return frame

with st.container(border=True):
    c1,c2,c3=st.columns([1,1.2,1.3])
    mode=c1.selectbox("Study window",["Historical decades","Available data preview"],index=1,key="study_window")
    view=c2.selectbox("Map view",["Historical districts","Citywide decade totals","Neighborhoods + clusters"] if mode=="Historical decades" else ["Neighborhoods + clusters"],index=2 if mode=="Historical decades" and st.session_state.get("active_import") is not None else 0)
    scope=c3.selectbox("Crime focus",["Property + interpersonal danger","Property crime","Interpersonal danger"])
    t1,t2=st.columns(2)
    show_neighborhoods=t1.toggle("Neighborhood boundaries",value=False,help="Optional observational context; never a clustering input.")
    show_streets=t2.toggle("Major streets & labels",value=True)
    comparison=st.selectbox('Compare locations using', ['Distance-decay incident clusters', *METHODS, 'Foot traffic · uploaded visits'],
        index=0, disabled=view!='Neighborhoods + clusters',
        help='Distance clusters use incident coordinates. Census rate views retain their measured tract geography. Foot traffic requires an annual visits file.')
    distance_mode=comparison=='Distance-decay incident clusters'
    bandwidth=st.slider('Distance scale · metres',100,750,250,50,
        help='Nearby incidents contribute more: 61% weight at this distance, 14% at twice it. Core locations connect within this distance. Larger scales can merge nearby clusters.') if distance_mode and view=='Neighborhoods + clusters' else 250
    census_mode=comparison in METHODS and view=='Neighborhoods + clusters'
    adjusted=comparison=='Foot traffic · uploaded visits' and view=='Neighborhoods + clusters'
    allowed=METHODS[comparison][2] if census_mode else None
    if allowed:
        st.caption('This comparison uses only: '+', '.join(sorted(allowed))+'. The crime-focus menu applies to other comparisons.')
    elif census_mode:
        st.caption('Resident population provides context for selected offenses. It does not measure visitors, foot traffic or individual risk.')
    if distance_mode and view=='Neighborhoods + clusters':
        st.caption('Clusters follow incident locations with distance decay. Rounded outlines show their extent; no grid or neighborhood boundaries define membership. This view shows concentration, not exposure-adjusted risk.')
    with st.expander("Refine offenses, clustering & imports"):
        defaults=PROPERTY+VIOLENT if scope.startswith("Property +") else PROPERTY if scope=="Property crime" else VIOLENT
        if allowed:defaults=[o for o in PROPERTY+VIOLENT if o in allowed]
        offenses=st.multiselect("Included incident offenses",defaults if allowed else PROPERTY+VIOLENT,default=defaults)
        p1,p2,p3=st.columns(3)
        threshold=p1.slider("Hotspot threshold · × reference",1.0,5.0,1.5,.1)
        minimum=p2.slider("Minimum distance-weighted support" if distance_mode else "Minimum incidents per analysis area",1,100,10 if distance_mode else 5)
        opacity=p3.slider("Overlay opacity",.1,.8,.65,.05)
        smoothing=st.slider('Rate stabilization · prior incident weight',0,20,5,
            help='Pulls small-count Census ratios toward the pooled reference. Zero shows raw ratios. A fixed sensitivity setting, not a fitted model.') if census_mode else 0
        u1,u2=st.columns(2)
        uploaded=u1.file_uploader("Historical incidents · CSV",type="csv")
        exposure_upload=u2.file_uploader("Annual foot traffic · CSV",type="csv")

try:
    path=ROOT/"data/incidents_geo.parquet"
    d=normalize(pd.read_csv(uploaded)) if uploaded else st.session_state.get('active_import')
    if d is None:d=local_data(path.stat().st_mtime)
    exposure=exposure_frame(pd.read_csv(exposure_upload)) if adjusted and exposure_upload else None
    census_geo,census_source=load_exposure() if census_mode else (None,None)
    neighborhoods,districts,boundary=load_geography()
    hist=pd.read_csv(ROOT/'data/historical/district_annual.csv',dtype={'district':str})
    city=pd.read_csv(ROOT/'data/historical/doj_long_beach.csv')
    city=city.loc[city.NCICCode.eq('Long Beach') & city.Year.between(1990,2019)].copy()
except (ValueError,OSError,KeyError) as error:
    st.error(str(error));st.stop()

if st.session_state.get('active_import') is not None:
    st.info('Using your geocoded import for incident layers. Historical summary views retain their separate official sources.')
    if st.button('Use the local incident dataset instead'):
        del st.session_state['active_import'];st.rerun()
periods=DECADES if mode=="Historical decades" else {str(y):(int(y),int(y)+1) for y in sorted(d.year.dropna().astype(int).unique())}
selected=st.multiselect("Periods",list(periods),default=list(periods) if mode=="Historical decades" else [list(periods)[-1]])
years={y for label in selected for y in range(*periods[label])}
selected_d=d.loc[d.year.isin(years) & d.nibrs_offense.isin(offenses)]
hist=hist.loc[hist.year.isin(years)].copy()
city=city.loc[city.Year.isin(years)].copy()
property_cols=['residential_burglary','commercial_burglary','auto_burglary','grand_theft','petty_theft','bike_theft','auto_theft','arson']
danger_cols=['murder','robbery','aggravated_assault']
cols=property_cols+danger_cols if scope.startswith('Property +') else property_cols if scope=='Property crime' else danger_cols
hist['count']=hist[cols].sum(axis=1)
city['property_count']=city.Property_sum+pd.to_numeric(city.GrandTotal_sum,errors='coerce')
city['danger_count']=city.Homicide_sum+city.Robbery_sum+city.AggAssault_sum
city['count']=city.property_count+city.danger_count if scope.startswith('Property +') else city.property_count if scope=='Property crime' else city.danger_count

if view=='Historical districts':
    loaded=len(hist);total=int(hist['count'].sum());coverage=f"{hist.year.min()}–{hist.year.max()}" if len(hist) else 'None'
    unit='district-year summaries'
elif view=='Citywide decade totals':
    loaded=len(city);total=int(city['count'].sum());coverage=f"{city.Year.min()}–{city.Year.max()}" if len(city) else 'None';unit='agency-year summaries'
else:
    loaded=len(selected_d);total=len(assign_cells(selected_d));coverage=f"{int(selected_d.year.min())}–{int(selected_d.year.max())}" if len(selected_d) else 'None';unit='incident records'

a,b,c=st.columns(3)
a.markdown(f"**Loaded records: {loaded:,}**  \n{unit}")
b.markdown(f"**{'Selected offenses' if view!='Neighborhoods + clusters' else 'Located incidents'}: {total:,}**")
c.markdown(f"**Years covered: {coverage}**")

st.subheader({"Historical districts":"Historical reporting districts", "Citywide decade totals":"Three decades, citywide", "Neighborhoods + clusters":"Neighborhoods & spatial clusters"}[view])
st.caption("Click a shape to inspect its observations. Map layers never supply neighborhood labels to clustering.")
map_slot=st.container()
m=new_map(boundary)
exports=[]
if view=='Historical districts':
    st.caption("Click a district for annual counts. Purple intensity shows selected offense counts; gray means no report row. These are observations, not unsupervised clusters.")
    if not hist.empty:
        grouped=district_layer(m,districts,hist,', '.join(selected))
        mapped=set(grouped.index)
        geom_ids={str(f['properties']['PO_RD_NO']).zfill(3) for f in districts['features']}
        unmapped=hist.loc[~hist.district.isin(geom_ids),'count'].sum()
        st.caption(f"2010s coverage: 2013–2019 only (7 of 10 years). 1990s and 2000s district data were not found in the public archive. {int(unmapped):,} selected offenses have no matching district geometry and are excluded from the map.")
    else:
        st.info("No district reports for these selected periods. Citywide decade totals are available for 1990–2019.")
    st.caption("Historical focus: burglary, theft, vehicle theft and arson; danger includes homicide, robbery and aggravated assault. Vandalism and simple assault are unavailable separately in these reports. Incident-specific controls do not apply to historical summaries.")
    st.download_button("Download selected district summaries",hist.to_csv(index=False),'lbc-historical-districts.csv')
    with st.expander("District source quality"):
        st.write("Every extracted row reconciles its offense sum to its printed Part I total. Some printed annual footers differ from the sum of their district rows (including three Part I offenses in 2013 and one in 2014). We preserve district values, do not force them to match, and exclude Part II offenses. Current boundaries are a reference geography; their historical equivalence is not verified.")
elif view=='Citywide decade totals':
    st.caption("California DOJ · Long Beach Police Department agency totals. These have no neighborhood locations and cannot reveal spatial hotspots.")
    for label in selected:
        start,end=periods[label];part=city.loc[city.Year.ge(start)&city.Year.lt(end)]
        st.write(f"**{label}** · {int(part['count'].sum()):,} selected offenses · {len(part)}/10 years")
    if selected and len(city):
        focus=st.selectbox("Decade shown on the city shape",selected)
        start,end=periods[focus];part=city.loc[city.Year.ge(start)&city.Year.lt(end)]
        from shapely.geometry import mapping
        color=COLORS[list(periods).index(focus)%len(COLORS)]
        folium.GeoJson(mapping(boundary),style_function=lambda _:dict(fillColor=color,fillOpacity=.65,color='#5a2d87',weight=2),
            tooltip=f"Long Beach · {focus} · {int(part['count'].sum()):,} selected offenses").add_child(readable_popup(f"<b>Long Beach · {focus}</b><br>{int(part['count'].sum()):,} reported offenses across {len(part)} years.<br>Citywide aggregate only; uniform fill does not indicate uniform crime.")).add_to(m)
        st.line_chart(city.set_index('Year')[['count']].rename(columns={'count':'Reported offenses'}),color='#8842db',height=180)
    st.caption("Property = burglary + larceny/theft + vehicle theft + arson. Danger = homicide + robbery + aggravated assault. Annual totals follow agency reporting definitions; they are not pedestrian-adjusted and are kept separate from district and incident datasets.")
    st.download_button("Download selected citywide years",city.to_csv(index=False),'lbc-citywide-years.csv')
else:
    located=assign_cells(selected_d)
    located=attach_neighborhoods(located)
    available=bool(d.year.isin(years).any())
    if show_neighborhoods:neighborhood_layer(m,neighborhoods,located,', '.join(selected),available)
    st.caption("Click a colored cluster for its observations. Use the map’s layer menu to show clustered locations. Census comparisons retain tract-level rates; uploaded pedestrian data retains its supplied grid resolution.")
    if not available:st.info("Historical incident locations are still unavailable. Use Historical districts for 2013–2019 observations or Citywide decade totals for all three decades.")
    if census_mode:
        st.info('Census benchmark: 2020–2024 estimates, used as a fixed comparison for recent years. Counts cover the observed dates below and are not annualized. This does not control for foot traffic, reporting differences or other crime predictors.')
        st.caption('Only tracts at least 99.9% inside the study footprint, with ≥100 denominator units and a published margin of error ≤50% of the estimate, enter the reference. Zero-incident tracts are included. Uncolored areas can mean below threshold or excluded coverage.')
    else:
        st.caption("Pedestrian adjustment requested · requires matching exposure" if adjusted else "Distance-decay concentration · not adjusted for exposure")
    for i,label in enumerate(periods):
        if label not in selected or not d.year.between(periods[label][0],periods[label][1]-1).any():continue
        try:
            if distance_mode:
                cells,stats=analyze_distance(d,periods[label],offenses,boundary,bandwidth,threshold,minimum)
            elif census_mode:
                cells,stats=analyze_census(d,periods[label],offenses,census_geo,boundary,comparison,threshold,minimum,smoothing)
            else:
                cells,stats=analyze(d,periods[label],offenses,exposure,adjusted,threshold,minimum)
        except ValueError as error:st.warning(f"{label}: {error}");continue
        if distance_mode:
            distance_layer(m,cells,boundary,label,COLORS[i%len(COLORS)],opacity,bandwidth)
            st.caption(f"{label} · {stats['clusters']} spatial clusters · {stats['clustered']:,} clustered incidents · {stats['noise']:,} outside clusters · {stats['inside']:,}/{stats['selected']:,} selected records located inside the city footprint.")
        elif census_mode:
            census_layer(m,cells,census_geo,boundary,label,COLORS[i%len(COLORS)],opacity)
            st.caption(f"{label} · {stats['clusters']} benchmark hotspots · {stats['matched']:,}/{stats['selected']:,} selected records used · {stats['eligible_tracts']} eligible tracts · {stats['excluded_tracts']} excluded tracts. Source dates: {stats['date_min']} through {stats['date_max']}.")
            st.caption(f"Location coverage: {stats['located']:,} matched locations in the study window; {stats['inside']:,} inside the city footprint; {stats['inside']-stats['matched']:,} inside-city records excluded from rates because tract coverage or exposure is inadequate. Reference is the pooled rate across eligible tracts, not the whole city.")
        else:
            cluster_layer(m,cells,boundary,label,COLORS[i%len(COLORS)],opacity,adjusted)
            st.caption(f"{label} · {stats['clusters']} clusters · {stats['located']:,}/{stats['selected']:,} records located")
        cells['period']=label;exports.append(cells)
if show_streets:street_layer(m)
folium.LayerControl(collapsed=True,position='bottomright').add_to(m)
from folium.plugins import Fullscreen
Fullscreen(position='topleft',title='Explore fullscreen',title_cancel='Exit fullscreen').add_to(m)
with map_slot:
    # Remount changed analyses: Leaflet can otherwise retain old toggled layers.
    incident_signature=int(pd.util.hash_pandas_object(selected_d[['id','lat','lon','is_geocoded']],index=False).sum())
    exposure_signature=int(pd.util.hash_pandas_object(exposure,index=False).sum()) if exposure is not None else 0
    map_signature=hashlib.sha256(json.dumps([view,comparison,selected,offenses,bandwidth,threshold,minimum,
        smoothing,opacity,show_neighborhoods,show_streets,incident_signature,exposure_signature]).encode()).hexdigest()[:16]
    st_folium(m,height=680,use_container_width=True,returned_objects=[],key='lbc-'+map_signature)
st.caption("Map: City of Long Beach neighborhood and police reporting-district geometry. Major streets use official city centerlines clipped to the study footprint. No surrounding-city basemap. Scroll to zoom, drag to explore, or open fullscreen.")
if exports:st.download_button("Download cluster locations · CSV" if distance_mode else "Download analysis areas · CSV",pd.concat(exports).to_csv(index=False),'lbc-hotspots.csv','text/csv')

with st.expander("How the clustering works", expanded=False):
    st.write('Distance-decay clusters operate on geocoded coordinates in a local metre approximation. Each incident contributes exp(−0.5 × (distance / scale)²) to nearby support, cut off at three scales. Repeated records at the same geocoded location retain their counts. Core locations exceed both the minimum weighted support and the chosen multiplier of incident-weighted mean support. Core locations within one distance scale connect; other locations attach to their nearest core within that scale, or remain outside clusters. Border points never bridge two core groups. This is a custom density-clustering method, not standard DBSCAN or a statistical significance test.')
    st.write('The distance slider changes the model, not just the drawing. Outlines merge circular display buffers around member locations (55% of the distance scale), clipped to Long Beach. They are not KDE contours, exact hotspot boundaries, or inferred incident locations. Outlines may overlap even though membership is unique. Density near the city boundary can be underestimated because no edge correction is applied. Keep settings fixed when comparing years; IDs do not identify the same cluster across periods.')
    st.write('Census comparison: use the native 2024 Census tracts and the ACS 2020–2024 population, housing-unit or household-vehicle estimate. Residential burglary uses homes; vehicle theft and auto burglary use household vehicles. Vehicle estimates omit visiting vehicles and parking duration. Other selected offenses can be compared per resident, but that is a descriptive population benchmark, not a measure of personal risk or pedestrian activity.')
    st.write('For eligible tracts, expected incidents = denominator × pooled incident rate. Stabilized ratio = (observed + prior weight) / (expected + prior weight). The default weight of 5 reduces small-count extremes; set it to zero to inspect sensitivity. Tracts above the threshold and minimum count join along shared edges. This is exploratory, not a significance test. ACS margins are disclosed and high relative uncertainty is excluded; uncertainty is not propagated into the hotspot score.')
    st.write("Uploaded pedestrian comparisons retain the fixed 500 m grid matching their denominators. Their reference is total incidents divided by total pedestrian visits across exposure-covered cells, including zero-incident cells. This mode requires exposure for every year in the selected period and at least some incident records in each year. This does not certify complete reporting: verify full-year source coverage before interpreting comparisons.")
    st.write("Only successfully geocoded locations within the Long Beach study window enter the grid. Block-level geocoding, reporting changes, small denominators, grid placement, and unequal coverage affect results. Foot traffic is a useful denominator for street exposure, but homes and vehicles may require household and vehicle denominators.")

with st.expander("Sources & historical coverage"):
    st.markdown('[Census ACS 5-year data](https://www.census.gov/data/developers/data-sets/acs-5year.html) · 2020–2024 tables B01003 (population), B25001 (housing units), B25046 (household vehicles). Estimates and 90% margins downloaded through the [Census Reporter API](https://api.censusreporter.org/); matching 2024 tract geometry comes from Census TIGERweb. These are five-year survey estimates, not annual counts. No Census benchmark is applied to the historical decades.')
    if census_source:st.download_button('Download Census source manifest',json.dumps(census_source,indent=2),'lbc-census-source.json')
    st.markdown("[California DOJ annual crime data](https://data-openjustice.doj.ca.gov/sites/default/files/dataset/2026-07/Crimes_and_Clearances_with_Arson-1985-2025.csv) · exact agency: Long Beach, Los Angeles County; CSU Long Beach is excluded. All 30 years from 1990–2019 are present.")
    st.markdown("[LBPD annual district reports](https://www.longbeach.gov/police/crime-info/crime-statistics/crime-statistics-archive/) · 2013–2019. Earlier decades and 2010–2012 still lack public spatial data in the sources inspected. These summaries are never expanded into synthetic incidents.")
    st.write("The DOJ README documents changes in agency reporting coverage, including Long Beach City College reporting. Agency totals are not guaranteed to represent a geographically constant city footprint. Inspect original source definitions before trend or causal analysis.")

with st.expander("Bring in historical data and foot traffic"):
    st.write("Historical CSV replaces the local dataset for this session. Required fields: id, date_reported, lat, lon, nibrs_offense, is_geocoded. Use stable unique IDs, ISO dates, WGS84 coordinates, and true only for real geocodes (never fallback centroids). Duplicate IDs are removed. Map historic offense names to the listed categories using a documented crosswalk.")
    st.download_button("Incident CSV template", "id,date_reported,lat,lon,nibrs_offense,is_geocoded\n", "historical-incidents-template.csv")
    st.write("Exposure CSV: x, y, year, pedestrian_visits. Supply positive annual visit totals for every included cell-year, measured consistently across decades, including cells with zero incidents. Use the grid download to align locations. Missing or zero exposure is excluded, never replaced with population or invented traffic.")
    grid = assign_cells(d)[["x","y"]].drop_duplicates().sort_values(["x","y"])
    grid["south"] = [bounds(x,y)[0][0] for x,y in zip(grid.x,grid.y)]
    grid["west"] = [bounds(x,y)[0][1] for x,y in zip(grid.x,grid.y)]
    grid["north"] = [bounds(x,y)[1][0] for x,y in zip(grid.x,grid.y)]
    grid["east"] = [bounds(x,y)[1][1] for x,y in zip(grid.x,grid.y)]
    st.download_button("Download occupied grid cells", grid.to_csv(index=False), "lbc-grid.csv")
    st.download_button("Exposure CSV template", "x,y,year,pedestrian_visits\n", "exposure-template.csv")
    st.markdown("[LBPD historical statistics archive](https://www.longbeach.gov/police/crime-info/crime-statistics/crime-statistics-archive/) provides historical summaries. Citywide totals alone cannot establish spatial hotspots; geocoded historical incidents or consistent small-area counts are still needed.")

with st.expander("Research direction · does police spending help?"):
    st.write("The eventual outcome is property and violent crime frequency or an exposure-adjusted rate, not a person's neighborhood. Spatial clustering is exploratory and does not establish which predictors cause crime.")
    st.write("Next: assemble annual inflation-adjusted police expenditure, staffing, population, housing and vehicle exposure, land use, economic conditions, reporting practices, and pedestrian activity. Evaluate predictive performance with time and geography held out. For budget effects, use annual variation and a defensible comparison design, accounting for budgets responding to crime. Decade overlays alone cannot establish that spending reduces crime.")
st.caption("lbc analytics / Local research build · Reported incidents describe places and periods, not residents.")
