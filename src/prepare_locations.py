"""Geocode public Long Beach block addresses without inventing fallback locations.

python -m src.prepare_locations --input data/incidents.parquet --output data/incidents_geo.parquet
CSV inputs require id,date_reported,nibrs_offense,anonymizedaddress.
Only street addresses are sent to the Census service; no IDs, dates or offense data.
"""
import argparse
import json
from pathlib import Path
import pandas as pd
from .geocode import geocode_addresses, DEFAULT_CACHE, CENSUS_BENCHMARK
from .hotspots import normalize
from .neighborhoods import assign_neighborhoods


def prepare(frame, cache_path=DEFAULT_CACHE):
    required={'id','date_reported','nibrs_offense','anonymizedaddress'}
    if required-set(frame):raise ValueError('Missing columns: '+', '.join(sorted(required-set(frame))))
    d=frame.copy()
    # Validate identifiers and dates before any external request.
    if d.id.isna().any() or d.id.astype(str).str.strip().eq('').any():raise ValueError('Every row needs a stable nonempty id.')
    if pd.to_datetime(d.date_reported,errors='coerce',utc=True).isna().any():raise ValueError('Every row needs a valid report date.')
    d['anonymizedaddress']=d.anonymizedaddress.astype('string').str.strip().str.upper()
    # Attempt explicit numbered addresses and two-street intersections. Only returned
    # Match results with valid local coordinates are accepted; never invent a number.
    numbered=d.anonymizedaddress.str.match(r'^\d+\s+[A-Z0-9]',na=False)
    intersection=d.anonymizedaddress.str.match(r'^[A-Z0-9][A-Z0-9 .-]+ & [A-Z0-9][A-Z0-9 .-]+$',na=False)
    eligible=(numbered | intersection) & ~d.anonymizedaddress.str.contains(r'REDACT|WITHHELD|UNKNOWN|\bBLOCK\b|/',regex=True,na=False)
    cache=geocode_addresses(d.loc[eligible,'anonymizedaddress'].dropna().unique().tolist(),cache_path=cache_path)
    addresses=d.anonymizedaddress.where(eligible)
    matched={a:r for a,r in cache.items() if r.match_type=='Match'}
    d['lat']=pd.to_numeric(addresses.map({a:r.lat for a,r in matched.items()}),errors='coerce')
    d['lon']=pd.to_numeric(addresses.map({a:r.lon for a,r in matched.items()}),errors='coerce')
    d['geocode_status']=addresses.map({a:r.match_type for a,r in cache.items()}).fillna('Unsupported_or_missing_address')
    d['geocode_quality']=addresses.map({a:r.match_quality for a,r in cache.items()}).fillna('')
    d['is_geocoded']=d.lat.between(33.70,33.90)&d.lon.between(-118.27,-118.06)
    outside=d.geocode_status.eq('Match') & ~d.is_geocoded
    d.loc[outside,'geocode_status']='Outside_study_window'
    d.loc[~d.is_geocoded,['lat','lon']]=float('nan')
    d['geocode_provider']='US Census'
    d['geocode_benchmark']=CENSUS_BENCHMARK
    d['location_precision']='Address-range interpolation of supplied block address; not exact incident position'
    d.loc[intersection,'location_precision']='Intersection match; not exact incident position'
    d.loc[~d.is_geocoded,'location_precision']='Unlocated'
    d=normalize(d)
    d['neighborhood']=assign_neighborhoods(d)
    return d


def run(input_path,output_path):
    raw=pd.read_csv(input_path) if input_path.suffix=='.csv' else pd.read_parquet(input_path)
    result=prepare(raw)
    output_path.parent.mkdir(parents=True,exist_ok=True)
    if output_path.suffix=='.csv':result.to_csv(output_path,index=False)
    else:result.to_parquet(output_path,index=False)
    report={'input_records':len(raw),'unique_records':len(result),'located_records':int(result.is_geocoded.sum()),
            'missing_locations':int((~result.is_geocoded).sum()),'source_min':str(result.date_reported.min()),'source_max':str(result.date_reported.max()),
            'benchmark':CENSUS_BENCHMARK,'statuses':{str(k):int(v) for k,v in result.geocode_status.value_counts().items()},
            'note':'Current address-range geocoder; historical street changes require review. No fallback centroids.'}
    output_path.with_suffix('.audit.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
    return output_path

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();run(args.input,args.output)
