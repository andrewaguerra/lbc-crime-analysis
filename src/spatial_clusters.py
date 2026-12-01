"""Coordinate-based density clustering with Gaussian distance decay.

DBSCAN-style core connectivity, but with decayed local incident support rather
than a hard-radius neighbor count. No grid, tract, or neighborhood labels enter
this model. Rounded map envelopes are display geometry, not density contours.
"""
import numpy as np
import pandas as pd
from shapely import STRtree, points
from shapely.affinity import affine_transform
from shapely.ops import unary_union

MX = 111320 * np.cos(np.radians(33.8))
MY = 111320.
LON0, LAT0 = -118.27, 33.70


def project(lon, lat):
    """Local equirectangular metric approximation suitable for this city extent."""
    return (np.asarray(lon)-LON0)*MX, (np.asarray(lat)-LAT0)*MY


def decay(distance, bandwidth):
    return np.exp(-.5*(np.asarray(distance)/bandwidth)**2)


def cluster_locations(locations, bandwidth=250, threshold=1.5, minimum=10):
    """Return unique locations with counts, support, core status, and membership.

    Gaussian support is truncated at 3 bandwidths, includes colocated records,
    and is compared with incident-weighted mean support. Core nodes link within
    one bandwidth. Border nodes attach to their nearest core (deterministic ties)
    but never connect core components. Work is bounded to batches, not an NxN
    distance matrix. Input order does not change the result.
    """
    if not 25 <= bandwidth <= 1500 or not np.isfinite(threshold) or threshold <= 0 or minimum < 1:
        raise ValueError('Use a finite distance of 25–1500 m, a positive threshold and minimum support ≥1.')
    result = locations.groupby(['lon', 'lat'], sort=True).size().rename('incidents').reset_index()
    result['support'] = 0.
    result['score'] = 0.
    result['core'] = False
    result['cluster'] = -1
    result['bandwidth_m'] = bandwidth
    if result.empty:
        return result
    x, y = project(result.lon, result.lat)
    xy = np.column_stack([x, y])
    geometry = points(x, y)
    tree = STRtree(geometry)
    counts = result.incidents.to_numpy()
    support = np.zeros(len(result))
    # Point-index queries avoid assigning or aggregating into square cells.
    for start in range(0, len(result), 128):
        source, target = tree.query(geometry[start:start+128], predicate='dwithin', distance=3*bandwidth)
        source = source+start
        distances = np.linalg.norm(xy[source]-xy[target], axis=1)
        np.add.at(support, source, decay(distances, bandwidth)*counts[target])
    result['support'] = support
    reference = np.average(support, weights=counts)
    result['score'] = support/reference
    result['core'] = (support >= minimum) & result.score.ge(threshold)
    core_ids = np.flatnonzero(result.core.to_numpy())
    labels = np.full(len(result), -1, dtype=int)
    if not len(core_ids):
        return result
    core_tree = STRtree(geometry[core_ids])
    cluster = 0
    for seed in core_ids:
        if labels[seed] >= 0:
            continue
        labels[seed] = cluster
        stack = [seed]
        while stack:
            i = stack.pop()
            neighbors = core_ids[core_tree.query(geometry[i], predicate='dwithin', distance=bandwidth)]
            for j in neighbors:
                if labels[j] < 0:
                    labels[j] = cluster
                    stack.append(j)
        cluster += 1
    for i in np.flatnonzero(~result.core.to_numpy()):
        neighbors = core_ids[core_tree.query(geometry[i], predicate='dwithin', distance=bandwidth)]
        if not len(neighbors):
            continue
        distances = np.linalg.norm(xy[neighbors]-xy[i], axis=1)
        # Stable tie-breaking by sorted coordinate index.
        nearest = neighbors[np.lexsort((neighbors, distances))[0]]
        labels[i] = labels[nearest]
    result['cluster'] = labels
    return result


def analyze_distance(d, years, offenses, boundary, bandwidth=250, threshold=1.5, minimum=10):
    start, end = years
    scoped = d.loc[d.year.ge(start) & d.year.lt(end) & d.nibrs_offense.isin(offenses)]
    located = scoped.loc[scoped.is_geocoded & scoped.lat.between(33.70,33.90) & scoped.lon.between(-118.27,-118.06)]
    inside = located.loc[boundary.covers(points(located.lon.to_numpy(), located.lat.to_numpy()))]
    result = cluster_locations(inside, bandwidth, threshold, minimum)
    result['observation_start_year'] = start
    result['observation_end_year_exclusive'] = end
    result['comparison'] = 'Incident concentration; not exposure adjusted'
    stats = dict(selected=len(scoped), located=len(located), inside=len(inside),
                 clustered=int(result.loc[result.cluster.ge(0),'incidents'].sum()),
                 noise=int(result.loc[result.cluster.lt(0),'incidents'].sum()),
                 clusters=int(result.loc[result.cluster.ge(0),'cluster'].nunique()))
    return result, stats


def cluster_envelope(part, bandwidth, boundary):
    """Rounded 0.55h buffers of member locations; never a convex hull shortcut.

    Padding slightly exceeds half the link distance so connected members have
    readable merged envelopes. Different envelopes may overlap at border points;
    membership remains uniquely assigned by the algorithm, not polygon overlap.
    """
    x, y = project(part.lon, part.lat)
    geometry = unary_union([p.buffer(.55*bandwidth, quad_segs=12) for p in points(x, y)])
    geometry = affine_transform(geometry, [1/MX, 0, 0, 1/MY, LON0, LAT0])
    return geometry.intersection(boundary)
