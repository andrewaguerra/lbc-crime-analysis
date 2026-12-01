"""Descriptive ACS benchmark rates at the native Census tract geography."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from shapely import STRtree, points
from shapely.geometry import shape
from .hotspots import assign_cells

DATA = Path(__file__).resolve().parent.parent/'data/exposure'
METHODS = {
    'Residents · Census benchmark': ('population', 'residents', None),
    'Homes · residential burglary': ('housing', 'housing units', {'Burglary - Residential'}),
    'Vehicles · theft & auto burglary': ('vehicles', 'household vehicles', {'Motor Vehicle Theft', 'Auto Burglary'}),
}


def load_exposure():
    return json.loads((DATA/'acs2024_tracts.geojson').read_text()), json.loads((DATA/'source.json').read_text())


def analyze_census(d, years, offenses, geo, boundary, method, threshold=1.5, minimum=5, smoothing=5):
    """Use a fixed 2020–2024 stock benchmark, never call it annual foot traffic.

    Rates are reported-period counts per 1,000 benchmark units, not annualized.
    A fixed Gamma-Poisson prior shrinks relative rates toward one: (O+a)/(E+a).
    This is a sensitivity setting, not fitted empirical Bayes or significance.
    """
    start, end = years
    if start < 2020 or end > 2027 or end-start != 1:
        raise ValueError('The 2020–2024 Census benchmark supports single-year previews in 2020–2026 only; historical exposure is unavailable.')
    if method not in METHODS:
        raise ValueError('Unknown Census exposure method.')
    if smoothing < 0:
        raise ValueError('Smoothing must be nonnegative.')
    field, unit, allowed = METHODS[method]
    if allowed is not None and set(offenses)-allowed:
        raise ValueError(f'{method} only supports: '+', '.join(sorted(allowed)))
    scoped = d.loc[d.year.ge(start) & d.year.lt(end) & d.nibrs_offense.isin(offenses)]
    located = assign_cells(scoped)
    all_points = points(located.lon.to_numpy(), located.lat.to_numpy())
    inside = boundary.covers(all_points)
    coords = all_points[inside]
    features = sorted(geo['features'], key=lambda f: f['properties']['GEOID'])
    geometries = [shape(f['geometry']) for f in features]
    rows = []
    for f in features:
        p = f['properties']
        denominator = pd.to_numeric(p.get(field), errors='coerce')
        moe = pd.to_numeric(p.get(field+'_moe'), errors='coerce')
        reason = ''
        if p['study_fraction'] < .999:
            reason = 'Tract crosses study boundary'
        elif not np.isfinite(denominator) or denominator < 100:
            reason = 'Missing or fewer than 100 denominator units'
        elif not np.isfinite(moe) or moe < 0 or moe/denominator > .5:
            reason = 'Missing or high denominator uncertainty (MOE > 50%)'
        rows.append(dict(geoid=p['GEOID'], denominator=denominator, denominator_moe=moe,
                         unit=unit, exclusion=reason, incidents=0, benchmark='ACS 2020–2024',
                         observation_year=start))
    tracts = pd.DataFrame(rows)
    if len(coords):
        point_idx, tract_idx = STRtree(geometries).query(coords, predicate='intersects')
        # Boundary points can match two tracts: stable GEOID order assigns once.
        matches = pd.DataFrame({'point': point_idx, 'tract': tract_idx}).sort_values(['point','tract']).drop_duplicates('point')
        counts = matches.groupby('tract').size()
        tracts.loc[counts.index, 'incidents'] = counts.values
    eligible = tracts.exclusion.eq('')
    if not eligible.any():
        raise ValueError('No tracts have adequate Census exposure coverage.')
    reference = tracts.loc[eligible, 'incidents'].sum()/tracts.loc[eligible, 'denominator'].sum()
    for col in ['rate', 'expected', 'raw_score', 'score']:
        tracts[col] = np.nan
    tracts.loc[eligible, 'rate'] = tracts.loc[eligible, 'incidents']/tracts.loc[eligible, 'denominator']*1000
    tracts.loc[eligible, 'expected'] = tracts.loc[eligible, 'denominator']*reference
    if reference > 0:
        tracts.loc[eligible, 'raw_score'] = tracts.loc[eligible, 'incidents']/tracts.loc[eligible, 'expected']
        tracts.loc[eligible, 'score'] = (tracts.loc[eligible, 'incidents']+smoothing)/(tracts.loc[eligible, 'expected']+smoothing)
    else:
        tracts.loc[eligible, ['raw_score', 'score']] = 0.
    tracts['smoothing'] = smoothing
    tracts['cluster'] = -1
    pending = set(tracts.index[eligible & tracts.score.ge(threshold) & tracts.incidents.ge(minimum)])
    tree = STRtree(geometries)
    cluster = 0
    while pending:
        seed = min(pending)
        pending.remove(seed)
        stack = [seed]
        while stack:
            i = stack.pop()
            tracts.loc[i, 'cluster'] = cluster
            for j in tree.query(geometries[i], predicate='intersects'):
                # Require a shared edge, not a single corner.
                if j in pending and geometries[i].boundary.intersection(geometries[j].boundary).length > 1e-8:
                    pending.remove(j)
                    stack.append(j)
        cluster += 1
    all_year = d.loc[d.year.eq(start), 'date_reported'].dropna()
    stats = dict(selected=len(scoped), located=len(located), inside=int(inside.sum()),
                 matched=int(tracts.loc[eligible, 'incidents'].sum()),
                 eligible_tracts=int(eligible.sum()), excluded_tracts=int((~eligible).sum()),
                 clusters=cluster, reference_per_1000=reference*1000,
                 date_min=str(all_year.min().date()) if len(all_year) else 'none',
                 date_max=str(all_year.max().date()) if len(all_year) else 'none')
    return tracts, stats
