"""Cache selected official Long Beach street centerlines, clipped to the study footprint."""
import json
from pathlib import Path
import requests
from shapely.geometry import shape,mapping
from shapely.ops import unary_union

URL='https://services6.arcgis.com/yCArG7wGXGyWLqav/ArcGIS/rest/services/street_types/FeatureServer/0/query'
NAMES=['LONG BEACH BLVD','ATLANTIC AVE','CHERRY AVE','BELLFLOWER BLVD','E ANAHEIM ST','W ANAHEIM ST','E OCEAN BLVD','W OCEAN BLVD','E PACIFIC COAST HWY','W PACIFIC COAST HWY','E WILLOW ST','W WILLOW ST','E 7TH ST','W 7TH ST']

def run():
    root=Path(__file__).resolve().parent.parent/'data'
    boundary=unary_union([shape(f['geometry']) for f in json.loads((root/'reporting_districts.geojson').read_text())['features']])
    where='full_name IN ('+','.join("'"+n+"'" for n in NAMES)+')'
    features=[];offset=0
    while True:
        r=requests.get(URL,params={'where':where,'outFields':'full_name','outSR':4326,'f':'geojson','resultOffset':offset,'resultRecordCount':1000,'orderByFields':'FID'},timeout=45)
        r.raise_for_status();j=r.json()
        if 'error' in j:raise ValueError(j['error'])
        batch=j.get('features',[])
        for f in batch:
            geom=shape(f['geometry']).intersection(boundary)
            if not geom.is_empty:
                f['geometry']=mapping(geom);features.append(f)
        if not j.get('properties',{}).get('exceededTransferLimit') and len(batch)<1000:break
        if not batch:break
        offset+=len(batch)
    assert features
    (root/'major_streets.geojson').write_text(json.dumps({'type':'FeatureCollection','features':features,'source':URL}))
    print(f'Cached {len(features)} clipped street segments.')
if __name__=='__main__':run()
