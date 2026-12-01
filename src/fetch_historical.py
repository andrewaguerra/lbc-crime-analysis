"""Download official historical sources. Run python -m src.fetch_historical.

PDF extraction dependency: pip install -r requirements-history.txt
"""
import json
from pathlib import Path
import pandas as pd
import requests
from .historical import parse_report

ROOT=Path(__file__).resolve().parent.parent/'data'

def run():
    folder=ROOT/'historical'
    sources=json.loads((folder/'sources.json').read_text())
    for source in sources:
        path=folder/(source['name']+'.pdf')
        if not path.exists():
            r=requests.get(source['url'],timeout=60);r.raise_for_status();path.write_bytes(r.content)
    frames=[parse_report(p) for p in sorted(folder.glob('*-rd.pdf'))]
    pd.concat(frames,ignore_index=True).to_csv(folder/'district_annual.csv',index=False)
    url=json.loads((folder/'doj_source.json').read_text())['url']
    r=requests.get(url,timeout=90);r.raise_for_status()
    from io import BytesIO
    df=pd.read_csv(BytesIO(r.content),low_memory=False)
    df=df.loc[df.NCICCode.eq('Long Beach') & df.County.eq('Los Angeles County') & df.Year.between(1990,2019)]
    assert set(df.Year)==set(range(1990,2020)) and len(df)==30
    df.to_csv(folder/'doj_long_beach.csv',index=False)
    url='https://services6.arcgis.com/yCArG7wGXGyWLqav/arcgis/rest/services/Police_Reporting_Districts/FeatureServer/0/query'
    r=requests.get(url,params={'where':'1=1','outFields':'*','outSR':4326,'f':'geojson'},timeout=60);r.raise_for_status()
    geo=r.json();assert geo.get('features') and not geo.get('exceededTransferLimit')
    (ROOT/'reporting_districts.geojson').write_text(json.dumps(geo))

if __name__=='__main__':run()
