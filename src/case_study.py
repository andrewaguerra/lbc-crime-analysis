"""Narrative pages and data intake for the lbc analytics case study."""
from pathlib import Path
import json
import pandas as pd
import streamlit as st

ROOT=Path(__file__).resolve().parent.parent
PAGES=['Overview','Explore the map','Methods','Data & geocoding','Findings & next steps']

def go(page):
    st.session_state['case_page']=page
    if page=='Explore the map' and st.session_state.get('active_import') is None:
        st.session_state['study_window']='Available data preview'

def activate_import():
    st.session_state['active_import']=st.session_state['geocoded_import']
    years=st.session_state['active_import']['year']
    st.session_state['study_window']='Historical decades' if years.between(1990,2019).any() else 'Available data preview'
    go('Explore the map')

def clear_geocode_result():
    st.session_state.pop('geocoded_import',None)

def intro():
    st.markdown('<div class="eyebrow">A LONG BEACH CRIME CASE STUDY · IN PROGRESS</div>',unsafe_allow_html=True)
    st.markdown('## Where crime concentrates.\n## What might explain it.')
    st.write('A place can report more crime simply because more people pass through it. This project asks a harder question: which areas experience disproportionately high levels of property crime and interpersonal harm once exposure is taken into account—and how have those patterns changed?')
    st.write('Long Beach is the setting. The intended historical comparison spans the 1990s, 2000s and 2010s. Recent incident locations provide a working spatial analysis while historical location records and consistent pedestrian exposure are being sought.')
    a,b=st.columns([1,1])
    a.button('Explore the interactive map',type='primary',on_click=go,args=('Explore the map',),use_container_width=True)
    b.button('See the data and its limits',on_click=go,args=('Data & geocoding',),use_container_width=True)
    st.divider()
    st.subheader('Three questions guide the study')
    for number,title,body in [
        ('01','Where do hotspots move?','Compare geographic concentrations over time using incident coordinates and a consistent distance-decay scale. Neighborhood names never define cluster membership.'),
        ('02','What explains the pattern?','Test whether exposure, land use, housing, economic conditions and other factors predict reported crime. Separate offense types when their exposure differs.'),
        ('03','Does police spending help?','Eventually assess whether changes in police resources reduce property crime or interpersonal harm. This requires a causal design, not just a map or a correlation.')]:
        st.markdown(f'**{number} · {title}**')
        st.write(body)
    st.divider()
    st.subheader('What you can explore today')
    a,b,c=st.columns(3)
    with a:
        st.markdown('**1990–2019**');st.write('Annual citywide totals across all three decades. Historical context, without incident locations.')
    with b:
        st.markdown('**2013–2019**');st.write('Reporting-district observations. Click a region to inspect its available annual counts.')
    with c:
        st.markdown('**Recent incidents**');st.write('Geocoded locations, spatial clusters, and Census benchmarks per resident, home or household vehicle. Neighborhood summaries provide context.')
    st.caption('Reported offenses describe recorded events in places. They are not a measure of the character of a neighborhood or its residents.')

def methods():
    st.header('Methods')
    st.write('The study separates descriptive mapping, prediction, and causal inference. Each answers a different question and requires different evidence.')
    st.subheader('1 · Prepare the locations')
    st.write('Validate IDs and dates, remove duplicate IDs, and geocode supplied Long Beach block addresses or explicit intersections. Keep the source offense label, match status, locator benchmark and precision. Unmatched, ambiguous, redacted and out-of-window locations do not enter the hotspot map. No neighborhood or division center is substituted.')
    st.caption('The current Census address locator estimates points along address ranges. A matching block address is not an exact crime-scene location. Historical street changes require additional review; current matches do not establish historical accuracy.')
    st.subheader('2 · Discover spatial concentrations')
    st.write('The default map clusters incident coordinates directly. Gaussian distance decay makes nearby incidents contribute more strongly to local density. Core locations exceed the selected density multiplier and minimum weighted support; nearby core locations connect within the distance scale. Other locations attach to their nearest core within that scale, or remain unclustered. Sparse border points cannot join two core groups. The algorithm never receives neighborhood names as an outcome or feature.')
    st.write('The distance scale is adjustable in metres. Gaussian influence is about 61% at one scale, 14% at two, and cut off at three. The reference is mean support weighted by incident counts at observed locations. Repeated incidents at one geocoded location retain their counts. This is a custom density-clustering method with DBSCAN-style core connectivity, not standard DBSCAN. Use identical settings across periods; cluster IDs are period-specific.')
    st.write('Rounded map outlines merge display buffers around member locations, clipped to the city. They are not density contours, exact boundaries or exposure-adjusted risk regions. Separate cluster envelopes can overlap; membership is unique. Block geocoding limits precision and there is no boundary-edge correction. Census rates retain native Census tracts, and uploaded pedestrian denominators retain their 500 m grid, because smaller-area exposure is not measured.')
    st.write('This is exploratory clustering. It is not a significance test, a trained predictor, or proof that an area is intrinsically dangerous. Check sensitivity to distance scale, thresholds, location accuracy and time coverage before drawing conclusions.')
    st.subheader('3 · Account for exposure')
    st.write('When consistent annual cell-level pedestrian visits are supplied, compare reported offenses per 10,000 visits with the pooled rate in exposure-covered cells. Include zero-crime cells and require exposure for every study year. This describes an adjusted rate; it does not remove every confounder.')
    st.write('The map now includes downloaded ACS 2020–2024 estimates: residents for general context, housing units for residential burglary, and household vehicles for vehicle theft/auto burglary. Incident coordinates are assigned to native 2024 Census tracts. Neighborhood labels are never model inputs. These fixed survey estimates support recent single-year previews only; they do not provide historical pedestrian exposure or annual changes in exposure.')
    st.write('Only tracts at least 99.9% inside the study footprint, with at least 100 denominator units and a published 90% margin of error no greater than half the estimate, enter the benchmark. Zero-incident tracts are included. The pooled rate determines expected counts. Ratios are stabilized as (observed + 5) / (expected + 5) by default; the prior weight is adjustable. This reduces small-count extremes, but is not a significance test or a fitted predictor. Margins of error are disclosed, not propagated through the hotspot model.')
    st.write('Reported-period rates are not annualized. Household vehicles exclude visitors and parking duration; residents do not measure people passing through. Boundary exclusions and geocoding gaps can affect patterns. Use the map coverage counts and exported exclusions. No citywide annual pedestrian dataset has been integrated; the City’s manual counts cover selected locations and counting periods.')
    st.subheader('4 · Predict, then assess causality')
    st.write('Planned: compare interpretable count-model baselines using area-year observations, suitable exposure offsets, and time/geography holdouts. Evaluate calibration and error before considering more complex models.')
    st.write('A separate police-budget study would require inflation-adjusted annual expenditure, staffing, controls, and a credible comparison design. Budgets can respond to crime, so predictive importance alone cannot identify a spending effect.')
    with st.expander('Reproducibility and comparison rules'):
        st.write('Decades are non-overlapping: 1990–1999, 2000–2009 and 2010–2019. Keep citywide, district and incident datasets separate to prevent double counting. Current boundaries provide context; historical equivalence is unverified. Investigate UCR/NIBRS and agency-coverage changes before comparing totals.')
        st.download_button('Download system diagram · Markdown',(ROOT/'docs/system.md').read_text(),'lbc-system.md')

def data_page():
    st.header('Data & geocoding')
    st.write('Coordinates are the bridge between an incident record and a geographic hotspot. Citywide totals cannot be geocoded into individual events.')
    audit_path=ROOT/'data/incidents_geo.audit.json'
    if audit_path.exists():
        audit=json.loads(audit_path.read_text())
        a,b,c=st.columns(3)
        a.metric('Unique incident records',f"{audit['unique_records']:,}")
        b.metric('Located records',f"{audit['located_records']:,}")
        c.metric('Location coverage',f"{audit['located_records']/audit['unique_records']:.1%}")
        st.caption(f"Local snapshot: {audit['source_min'][:10]} to {audit['source_max'][:10]}. Coverage means a usable local match, not verified exact-address accuracy.")
        st.download_button('Download location audit',json.dumps(audit,indent=2),'lbc-location-audit.json')
    st.subheader('Historical location records')
    st.write('The inspected public sources provide annual citywide totals for 1990–2019 and district summaries for 2013–2019. Historical incident addresses or coordinates have not been obtained. LBPD directs specific data requests to its public records portal.')
    st.link_button('Open LBPD records portal','https://longbeachcapd.govqa.us/WEBAPP/_rs/supporthome.aspx')
    st.download_button('Download historical records request · draft',(ROOT/'docs/historical-records-request.md').read_text(),'lbpd-historical-records-request.md')
    st.caption('Draft prepared; no request has been submitted. Requests block-level locations, offense/date fields, original classifications, precision and coverage documentation. No personal identifiers or narratives are requested.')
    st.subheader('Geocode an incident file')
    st.write('Upload a public or approved-to-share CSV containing id, date_reported, nibrs_offense and anonymizedaddress. Dates must be ISO format; addresses must refer to Long Beach. Example formats: 2000 E 7TH ST or E 4TH ST & ROSWELL AV. Keep stable offense-level IDs when one incident has several offenses.')
    st.download_button('Download address-input template','id,date_reported,nibrs_offense,anonymizedaddress\n','lbc-address-template.csv')
    source=st.file_uploader('Incident addresses · CSV',type='csv',key='address_source',on_change=clear_geocode_result)
    st.caption('Geocoding sends only unique address strings plus Long Beach, CA to the US Census service. IDs, dates and offense details stay local. Results reuse a local address cache. The current locator does not reconstruct historical streets.')
    if source is not None and st.button('Geocode addresses with US Census',type='primary'):
        from .prepare_locations import prepare
        import requests
        try:
            with st.spinner('Matching locations and checking coverage…'):
                result=prepare(pd.read_csv(source))
            st.session_state['geocoded_import']=result
        except (ValueError,KeyError,requests.RequestException) as error:
            st.error(f'Geocoding could not complete: {error}')
    result=st.session_state.get('geocoded_import')
    if result is not None:
        st.success(f"Prepared {len(result):,} unique records; {int(result.is_geocoded.sum()):,} have usable locations. Others remain unlocated.")
        st.download_button('Download geocoded incidents',result.to_csv(index=False),'lbc-geocoded-incidents.csv')
        from .hotspots import PROPERTY, VIOLENT
        unsupported=result.loc[~result.nibrs_offense.isin(PROPERTY+VIOLENT),'nibrs_offense']
        if len(unsupported):
            st.warning(f'{len(unsupported):,} rows have offense labels outside the current map categories. Map historical codes using a documented crosswalk before interpreting filtered totals.')
            st.write('Labels outside the current categories: '+', '.join(unsupported.dropna().astype(str).unique()[:15]))
        st.caption('Results are retained for this session. Review offense labels and location quality before interpreting the map.')
        st.button('Use these records in the map',on_click=activate_import)
    st.divider()
    st.subheader('Sources')
    st.markdown('[ACS 2020–2024 five-year estimates](https://www.census.gov/data/developers/data-sets/acs-5year.html) · population (B01003), housing units (B25001), household vehicles (B25046), with 90% margins. Downloaded via [Census Reporter](https://censusreporter.org/), matched to Census TIGERweb 2024 tracts. Local source manifest: data/exposure/source.json. These support recent benchmarks, not historical pedestrian adjustment.')
    st.markdown('- [LBPD public incident feed](https://data.longbeach.gov/explore/dataset/lbpd-criminal-incident-data/)\n- [LBPD historical archive](https://www.longbeach.gov/police/crime-info/crime-statistics/crime-statistics-archive/)\n- [California DOJ annual crime data](https://data-openjustice.doj.ca.gov/sites/default/files/dataset/2026-07/Crimes_and_Clearances_with_Arson-1985-2025.csv)\n- [US Census geocoding documentation](https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html)')
    st.caption('Source PDFs, download manifests, extracted district rows and reconciliation files are retained locally. Printed district footers sometimes differ from their row sums; the map preserves the rows.')

def findings():
    st.header('Findings & next steps')
    st.write('This is an evolving case study, not a completed evaluation of policing. The current evidence supports descriptive views; causal findings would be premature.')
    st.subheader('What the evidence currently supports')
    st.write('The historical datasets can describe changes in reported offense totals. Recent geocoded records support exploratory concentration maps. Neighborhood popups summarize located records only; missing locations and reporting practices can affect the apparent pattern.')
    st.subheader('What remains unanswered')
    st.markdown('- How did incident-level hotspots move across the three historical decades? Historical locations and historical exposure are still needed.\n- Which areas remain high after accounting for activity? Recent Census benchmarks are available, but pedestrian activity, visitors, land use and reporting differences remain unmeasured.\n- Does police spending reduce crime? Annual budget data and a defensible causal comparison have not been analyzed.')
    st.subheader('Research sequence')
    st.markdown('1. Obtain historical incident locations and document coverage, offense codes and geography changes.\n2. Geocode and audit locations; publish match rates and uncertainty by year.\n3. Acquire exposure measures and compare hotspot stability across analysis settings.\n4. Evaluate predictors on held-out years and locations.\n5. Design and test a separate police-resource effect study.')
    st.button('Return to the map',on_click=go,args=('Explore the map',),type='primary')

def render(page):
    {'Overview':intro,'Methods':methods,'Data & geocoding':data_page,'Findings & next steps':findings}[page]()
    st.divider();st.caption('lbc analytics · Long Beach crime case study · Descriptive evidence first, causal claims only when supported.')
