"""Observation-only map layers. Nothing here supplies clustering features."""
import json
from html import escape
from pathlib import Path
import folium
from branca.element import Element, MacroElement, Template
from shapely.geometry import shape, mapping, box
from shapely.ops import unary_union, linemerge
from .neighborhoods import NAME_FIELD

DATA = Path(__file__).resolve().parent.parent/'data'

def geography():
    neighborhoods=json.loads((DATA/'neighborhoods.geojson').read_text())
    districts=json.loads((DATA/'reporting_districts.geojson').read_text())
    boundary=unary_union([shape(f['geometry']) for f in districts['features']])
    return neighborhoods,districts,boundary

def new_map(boundary):
    west,south,east,north=boundary.bounds
    m=folium.Map(location=[(south+north)/2,(west+east)/2],tiles=None,zoom_start=12,
                 zoom_snap=.1,min_zoom=11,max_zoom=16,control_scale=True)
    m.fit_bounds([[south,west],[north,east]],padding_top_left=(18,60),padding_bottom_right=(18,18))
    # Leaflet only sees its iframe. Center that iframe in the page when a popup
    # opens, so a partially scrolled map cannot put its popup above the viewport.
    reveal=MacroElement()
    reveal._template=Template("""{% macro script(this, kwargs) %}
    {{this._parent.get_name()}}.on('popupopen', function() {
        try {
            if (window.frameElement && !document.fullscreenElement) {
                window.frameElement.scrollIntoView({block:'center', behavior:'smooth'});
            }
        } catch (e) { /* Standard Leaflet auto-pan remains available. */ }
    });
    {% endmacro %}""")
    m.add_child(reveal)

    folium.map.CustomPane("hotspots",z_index=450,pointer_events=True).add_to(m)
    folium.map.CustomPane("street-context",z_index=470,pointer_events=False).add_to(m)
    m.get_root().header.add_child(Element('<style>.leaflet-container{background:#f6f3fc!important;font-family:system-ui}.leaflet-popup-content{font-size:13px;line-height:1.55;color:#29213b;max-height:230px;overflow-y:auto}.street-name{color:#453653;font:600 11px system-ui;white-space:nowrap;text-shadow:0 0 3px white,1px 1px white,-1px -1px white}.leaflet-control-layers{border:0!important;border-radius:10px!important} .leaflet-tooltip{font-family:system-ui}</style>'))
    folium.GeoJson(mapping(boundary),name='Long Beach outline',control=False,
        style_function=lambda _:dict(fillColor='#e9defa',fillOpacity=1,color='#7450a3',weight=2)).add_to(m)
    return m

def neighborhood_layer(m, geo, incidents, period_text, available):
    counts=incidents.groupby('neighborhood').size().to_dict() if 'neighborhood' in incidents else {}
    layer=folium.FeatureGroup(name='Neighborhood observations',show=True)
    for feat in geo['features']:
        name=feat['properties'].get(NAME_FIELD) or 'Unnamed area'
        subset=incidents.loc[incidents.neighborhood.eq(name)] if 'neighborhood' in incidents else incidents.iloc[:0]
        count=counts.get(name,0)
        detail=f'<b>{count:,}</b> selected located records' if available else 'No neighborhood-level records for the selected periods.'
        top=''.join(f'<li>{escape(str(k))}: {v:,}</li>' for k,v in subset.nibrs_offense.value_counts().head(3).items())
        popup=f'<b>{escape(name)}</b><br>{escape(period_text)}<br>{detail}<ul>{top}</ul><small>Observational only. Neighborhood labels do not enter clustering. Current boundaries are not historical boundaries.</small>'
        g=folium.GeoJson(feat,style_function=lambda _:dict(fillColor='#c8adef',fillOpacity=.04,color='#a28cb9',weight=.6),
             highlight_function=lambda _:dict(fillColor='#a36be8',fillOpacity=.18,weight=1.5),tooltip=name)
        g.add_child(readable_popup(popup));g.add_to(layer)
    layer.add_to(m)

def readable_popup(html):
    return folium.Popup(html,max_width=280,max_height=230,auto_pan=True,
                        keep_in_view=True,auto_pan_padding_top_left=[30,45],
                        auto_pan_padding_bottom_right=[30,40])


def cluster_layer(m,cells,boundary,label,color,opacity,adjusted):
    """Dissolve shared cell edges for display only; preserve model membership."""
    from .hotspots import bounds
    group=folium.FeatureGroup(name=label+' hotspots')
    for cluster,part in cells.loc[cells.cluster.ge(0)].groupby('cluster'):
        polygons=[]
        for row in part.itertuples():
            a,b=bounds(row.x,row.y)
            polygons.append(box(a[1],a[0],b[1],b[0]))
        geometry=unary_union(polygons).intersection(boundary)
        if geometry.is_empty:continue
        count=int(part.incidents.sum())
        rate=''
        if adjusted:
            rate=f'<br>{count/part.visits.sum()*10000:.2f} offenses / 10,000 visits'
        content=(f'<b>{escape(label)} · Hotspot {int(cluster)+1}</b><br>'
                 f'{count:,} incidents · {len(part)} connected cells{rate}<br>'
                 f'Cell concentration: {part.score.min():.2f}–{part.score.max():.2f}× reference'
                 '<hr><small>Computed from incident coordinates, independently of neighborhoods. '
                 'Only the display edges are merged. Counts refer to entire analysis cells; '
                 'the visible shape is clipped to Long Beach.</small>')
        g=folium.GeoJson(mapping(geometry),name=f'Hotspot {int(cluster)+1}',
             style_function=lambda _,c=color:dict(color=c,weight=3,fillColor=c,fillOpacity=opacity),
             highlight_function=lambda _:dict(weight=5,fillOpacity=min(.85,opacity+.15)),
             tooltip=f'{label} · Hotspot {int(cluster)+1} · {count:,} incidents',pane='hotspots')
        g.add_child(readable_popup(content));g.add_to(group)
    group.add_to(m)


def distance_layer(m, locations, boundary, label, color, opacity, bandwidth):
    from .spatial_clusters import cluster_envelope
    group = folium.FeatureGroup(name=label+' distance-decay clusters')
    dots = folium.FeatureGroup(name=label+' clustered locations', show=False)
    for cluster, part in locations.loc[locations.cluster.ge(0)].groupby('cluster'):
        geometry = cluster_envelope(part, bandwidth, boundary)
        count = int(part.incidents.sum())
        core = part.loc[part.core]
        content = (f'<b>{escape(label)} · Spatial cluster {int(cluster)+1}</b><br>'
                   f'{count:,} incidents at {len(part):,} geocoded locations<br>'
                   f'{len(core):,} core locations · {bandwidth:,} m distance scale<br>'
                   f'Core density: {core.score.min():.2f}–{core.score.max():.2f}× reference'
                   '<hr><small>Gaussian distance decay groups nearby incident locations. '
                   'Rounded outlines are display envelopes, not exact crime boundaries or density contours. '
                   'Counts follow cluster membership, not all points inside an outline. '
                   'Not adjusted for population or foot traffic. Block-level geocoding limits precision.</small>')
        g = folium.GeoJson(mapping(geometry), style_function=lambda _, c=color: dict(
            color=c, weight=2.5, fillColor=c, fillOpacity=opacity),
            highlight_function=lambda _: dict(weight=4, fillOpacity=min(.85, opacity+.1)),
            tooltip=f'{label} · Spatial cluster {int(cluster)+1} · {count:,} incidents', pane='hotspots')
        g.add_child(readable_popup(content));g.add_to(group)
        for row in part.itertuples():
            folium.CircleMarker([row.lat,row.lon], radius=2.5, color=color, weight=0,
                fill=True, fill_color=color, fill_opacity=.8,
                tooltip=f'{row.incidents} incidents · cluster {int(cluster)+1}').add_to(dots)
    group.add_to(m);dots.add_to(m)


def census_layer(m, tracts, geo, boundary, label, color, opacity):
    """Render native-tract rates; merge adjacent hotspot edges for legibility."""
    shapes = {f['properties']['GEOID']: shape(f['geometry']) for f in geo['features']}
    group = folium.FeatureGroup(name=label+' Census benchmark hotspots')
    for cluster, part in tracts.loc[tracts.cluster.ge(0)].groupby('cluster'):
        geometry = unary_union([shapes[g] for g in part.geoid]).intersection(boundary)
        count = int(part.incidents.sum())
        denominator = part.denominator.sum()
        unit = part.unit.iloc[0]
        content = (f'<b>{escape(label)} · Benchmark hotspot {int(cluster)+1}</b><br>'
                   f'{count:,} located incidents · {len(part)} connected Census tracts<br>'
                   f'{denominator:,.0f} {escape(unit)} (ACS 2020–2024)<br>'
                   f'{count/denominator*1000:.2f} incidents / 1,000 {escape(unit)}<br>'
                   f'Stabilized tract ratios: {part.score.min():.2f}–{part.score.max():.2f}× reference'
                   '<hr><small>Observed-period counts; not annualized. Census snapshot comparison, '
                   'not pedestrian exposure or individual victimization risk. Neighborhood names '
                   'are not model inputs. Rate shown is unsmoothed; hotspot membership uses stabilized ratios.</small>')
        g = folium.GeoJson(mapping(geometry), style_function=lambda _, c=color: dict(
            color=c, weight=3, fillColor=c, fillOpacity=opacity),
            highlight_function=lambda _: dict(weight=5, fillOpacity=min(.85, opacity+.15)),
            tooltip=f'{label} · Benchmark hotspot {int(cluster)+1} · {count:,} incidents', pane='hotspots')
        g.add_child(readable_popup(content));g.add_to(group)
    group.add_to(m)
    observations = folium.FeatureGroup(name=label+' Census tract details', show=False)
    for row in tracts.itertuples():
        geometry = shapes[row.geoid].intersection(boundary)
        if geometry.is_empty:
            continue
        detail = ('Excluded: '+escape(row.exclusion)) if row.exclusion else (
            f'{row.rate:.2f} incidents / 1,000 {escape(row.unit)}<br>'
            f'Denominator: {row.denominator:,.0f} ± {row.denominator_moe:,.0f} (90% ACS margin)<br>'
            f'Raw ratio: {row.raw_score:.2f}× · stabilized ratio: {row.score:.2f}×')
        g = folium.GeoJson(mapping(geometry), style_function=lambda _: dict(
            color='#9385aa', weight=.7, fillColor='#c8adef', fillOpacity=.08),
            tooltip=f'Census tract {row.geoid}')
        g.add_child(readable_popup(f'<b>{escape(label)} · Tract {row.geoid}</b><br>'
                   f'{row.incidents:,} located incidents<br>{detail}<hr><small>'
                   'ACS 2020–2024 benchmark. Observed-period counts; not annualized. '
                   'Gray/unfilled areas are not evidence of low crime.</small>'))
        g.add_to(observations)
    observations.add_to(m)


def street_layer(m):
    """Subtle street lines with one anchored label per major corridor."""
    geo=json.loads((DATA/'major_streets.geojson').read_text())
    group=folium.FeatureGroup(name='Major streets',show=True)
    folium.GeoJson(geo,style_function=lambda _:dict(color='#81748f',weight=1.1,opacity=.55),
                   interactive=False,pane='street-context').add_to(group)
    corridors={
        'Long Beach Blvd':(['LONG BEACH BLVD'],.78),
        'Atlantic Ave':(['ATLANTIC AVE'],.48),
        'Cherry Ave':(['CHERRY AVE'],.65),
        'Bellflower Blvd':(['BELLFLOWER BLVD'],.35),
        'Pacific Coast Hwy':(['E PACIFIC COAST HWY','W PACIFIC COAST HWY'],.35),
        'Anaheim St':(['E ANAHEIM ST','W ANAHEIM ST'],.7),
        'Ocean Blvd':(['E OCEAN BLVD','W OCEAN BLVD'],.6),
        'Willow St':(['E WILLOW ST','W WILLOW ST'],.63),
        '7th St':(['E 7TH ST','W 7TH ST'],.86),
    }
    for name,(names,fraction) in corridors.items():
        pieces=[shape(f['geometry']) for f in geo['features'] if f['properties']['full_name'] in names]
        if not pieces:continue
        merged=unary_union(pieces)
        if merged.geom_type=='MultiLineString':merged=linemerge(merged)
        lines=list(merged.geoms) if hasattr(merged,'geoms') else [merged]
        longest=max(lines,key=lambda g:g.length)
        point=longest.interpolate(fraction,normalized=True)
        folium.Marker([point.y,point.x],interactive=False,pane='street-context',
            icon=folium.DivIcon(html=f'<span class="street-name">{escape(name)}</span>',icon_size=(140,18),icon_anchor=(35,9))).add_to(group)
    group.add_to(m)


def district_layer(m,geo,frame,label):
    import branca.colormap as cm
    grouped=frame.groupby('district').agg(count=('count','sum'),years=('year','nunique'))
    maximum=max(1,int(grouped['count'].max())) if len(grouped) else 1
    scale=cm.LinearColormap(['#f0e6ff','#c69aff','#8b42e6','#4a1689'],vmin=0,vmax=maximum,
                           caption='Selected reported offenses · available years only')
    for feat in geo['features']:
        district=str(feat['properties']['PO_RD_NO']).zfill(3)
        present=district in grouped.index
        count=int(grouped.loc[district,'count']) if present else None
        years=int(grouped.loc[district,'years']) if present else 0
        fill=scale(count) if present else '#ebe7ef'
        subset=frame.loc[frame.district.eq(district)]
        annual='<br>'.join(f'{int(r.year)}: {int(r.count):,}' for r in subset.itertuples())
        detail=f'{count:,} selected offenses across {years} available years' if present else 'No report row available; not zero crime.'
        g=folium.GeoJson(feat,style_function=lambda _,c=fill:dict(fillColor=c,fillOpacity=.88,color='#ffffff',weight=.8),
            highlight_function=lambda _:dict(color='#30124e',weight=2),tooltip=f'Reporting district {district}')
        g.add_child(readable_popup(f'<b>Reporting district {district}</b><br>{escape(label)}<br>{detail}<hr>{annual}<hr><small>LBPD annual UCR reports. Current district geometry; historical boundary equivalence is unverified. Counts are not exposure-adjusted. Not a clustering input.</small>'));g.add_to(m)
    scale.add_to(m)
    return grouped
