"""Download a reproducible ACS benchmark: python -m src.fetch_exposure.

Only public aggregate estimates and boundaries are requested; no incident data
is transmitted. Census Reporter mirrors Census ACS estimates and 90% MOEs.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import requests
from shapely.geometry import shape
from .map_views import geography

ROOT = Path(__file__).resolve().parent.parent
RELEASE = 'acs2024_5yr'
API = f'https://api.censusreporter.org/1.0/data/show/{RELEASE}'
GEOMETRY = 'https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_ACS2024/MapServer/8/query'


def fetch():
    session = requests.Session()
    session.headers['User-Agent'] = 'LBCAnalytics/0.1 (local Long Beach crime exposure case study)'
    _, _, boundary = geography()
    params = dict(where="STATE='06' AND COUNTY='037'", geometry=','.join(map(str, boundary.bounds)),
                  geometryType='esriGeometryEnvelope', inSR=4326, spatialRel='esriSpatialRelIntersects',
                  outFields='GEOID,NAME', outSR=4326, returnGeometry='true', f='geojson')
    response = session.get(GEOMETRY, params=params, timeout=90)
    response.raise_for_status()
    geo = response.json()
    if geo.get('exceededTransferLimit') or not geo.get('features'):
        raise ValueError('Incomplete Census tract geometry response.')
    features = [f for f in geo['features'] if shape(f['geometry']).intersection(boundary).area > 1e-10]
    response = session.get(API, params={'table_ids': 'B01003,B25001', 'geo_ids': '140|05000US06037'}, timeout=90)
    response.raise_for_status()
    data = response.json()
    estimates_url = response.url
    if data['release']['id'] != RELEASE:
        raise ValueError('Unexpected ACS release.')
    for f in features:
        p = f['properties']
        values = data['data'].get('14000US'+p['GEOID'])
        if values is None:
            raise ValueError(f"Missing Census record for {p['GEOID']}")
        for name, table in [('population', 'B01003'), ('housing', 'B25001')]:
            column = table+'001'
            p[name] = values[table]['estimate'][column]
            p[name+'_moe'] = values[table]['error'][column]
        # Tiny differences in city/tract coastline and road geometry are tolerated.
        # Never allocate a tract's residents uniformly to arbitrary grid cells.
        p['study_fraction'] = shape(f['geometry']).intersection(boundary).area / shape(f['geometry']).area
    # County-wide B25046 queries can fail when a tract has no usable estimate.
    # Fetch bounded batches, retrying individual tracts only for missing batches.
    vehicle_urls = []
    vehicle_data = {}
    ids = ['14000US'+f['properties']['GEOID'] for f in features if (f['properties']['housing'] or 0) > 0]
    def vehicles(geoids):
        r = session.get(API, params={'table_ids': 'B25046', 'geo_ids': ','.join(geoids)}, timeout=90)
        vehicle_urls.append(r.url)
        if r.status_code == 400:
            if len(geoids) > 1:
                for geoid in geoids:
                    vehicles([geoid])
            return
        r.raise_for_status()
        vehicle_data.update(r.json()['data'])
    for offset in range(0, len(ids), 20):
        vehicles(ids[offset:offset+20])
    for f in features:
        p = f['properties']
        v = vehicle_data.get('14000US'+p['GEOID'], {}).get('B25046', {})
        p['vehicles'] = v.get('estimate', {}).get('B25046001')
        p['vehicles_moe'] = v.get('error', {}).get('B25046001')
    folder = ROOT/'data/exposure'
    folder.mkdir(parents=True, exist_ok=True)
    content = json.dumps({'type': 'FeatureCollection', 'features': features}, separators=(',', ':'))
    (folder/'acs2024_tracts.geojson').write_text(content)
    manifest = dict(release=data['release'], retrieved_at=datetime.now(timezone.utc).isoformat(),
                    estimates_url=estimates_url, vehicle_urls=vehicle_urls, geometry_url=GEOMETRY, geometry_params=params,
                    original_source='US Census Bureau ACS 2020–2024 five-year estimates',
                    delivery='Census Reporter public API mirror', tables=['B01003', 'B25001', 'B25046'],
                    features=len(features), sha256=hashlib.sha256(content.encode()).hexdigest())
    (folder/'source.json').write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))
    print('Tracts at least 99.9% within study footprint:', sum(f['properties']['study_fraction'] >= .999 for f in features))


if __name__ == '__main__':
    fetch()
