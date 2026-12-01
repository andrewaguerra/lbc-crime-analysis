import unittest
import numpy as np
import pandas as pd
from shapely.geometry import box, Point
from src.spatial_clusters import cluster_locations, analyze_distance, decay, cluster_envelope, MX, MY, LON0, LAT0
from src.hotspots import normalize


def locations(groups):
    return pd.DataFrame([dict(lon=LON0+(2000+x)/MX, lat=LAT0+(2000+y)/MY)
                         for x,y,n in groups for _ in range(n)])


class SpatialClusterTests(unittest.TestCase):
    def test_gaussian_support_falls_with_distance(self):
        values=decay(np.array([0,100,200,300]),100)
        np.testing.assert_allclose(values,[1,np.exp(-.5),np.exp(-2),np.exp(-4.5)])
        p=cluster_locations(locations([(0,0,10),(100,0,2)]),100,1,1)
        self.assertAlmostEqual(p.support.iloc[0],10+2*np.exp(-.5),places=7)
        self.assertAlmostEqual(p.support.iloc[1],2+10*np.exp(-.5),places=7)

    def test_distance_changes_membership_not_just_shape(self):
        d=locations([(0,0,10),(150,0,10),(1000,0,10)])
        small=cluster_locations(d,100,.1,5)
        large=cluster_locations(d,200,.1,5)
        self.assertEqual(small.cluster.nunique(),3)
        self.assertEqual(large.cluster.nunique(),2)
        self.assertEqual(large.cluster.iloc[0],large.cluster.iloc[1])
        self.assertNotEqual(large.cluster.iloc[1],large.cluster.iloc[2])

    def test_sparse_bridge_cannot_merge_clusters(self):
        d=locations([(0,0,20),(150,0,1),(300,0,1),(450,0,1),(600,0,20)])
        p=cluster_locations(d,200,.1,20)
        self.assertEqual(p.core.tolist(),[True,False,False,False,True])
        self.assertNotEqual(p.cluster.iloc[0],p.cluster.iloc[-1])
        self.assertEqual(p.cluster.iloc[2],-1)
        self.assertEqual(p.cluster.iloc[1],p.cluster.iloc[0])
        self.assertEqual(p.cluster.iloc[3],p.cluster.iloc[-1])

    def test_order_labels_and_grid_columns_do_not_change_clusters(self):
        d=locations([(0,0,10),(100,0,10),(900,0,10)])
        first=cluster_locations(d,200,.1,5)
        d['neighborhood']='ignored';d['x']=999;d['y']=-999
        second=cluster_locations(d.sample(frac=1,random_state=4),200,.1,5)
        pd.testing.assert_frame_equal(first,second)
        self.assertEqual(first.incidents.sum(),30)

    def test_empty_noise_and_invalid_parameters(self):
        p=cluster_locations(locations([(0,0,1)]),100,1,10)
        self.assertEqual(p.cluster.tolist(),[-1])
        self.assertTrue(cluster_locations(p.iloc[:0]).empty)
        with self.assertRaises(ValueError):cluster_locations(p,0)

    def test_scoping_boundary_and_rounded_geometry(self):
        d=locations([(0,0,10),(100,0,10),(2000,0,10)])
        d['id']=range(len(d));d['date_reported']='2026-01-01'
        d['is_geocoded']=True;d['nibrs_offense']='Robbery'
        d=normalize(d)
        boundary=box(LON0+1800/MX,LAT0+1800/MY,LON0+2500/MX,LAT0+2500/MY)
        p,stats=analyze_distance(d,(2026,2027),['Robbery'],boundary,200,.1,5)
        self.assertEqual(stats['inside'],20)
        self.assertEqual(stats['clustered']+stats['noise'],stats['inside'])
        outline=cluster_envelope(p,200,boundary)
        self.assertTrue(boundary.covers(outline))
        self.assertTrue(outline.covers(Point(p.lon.iloc[0],p.lat.iloc[0])))
        self.assertGreater(len(outline.exterior.coords),20)
        _,other=analyze_distance(d,(2025,2026),['Robbery'],boundary)
        self.assertEqual(other['clusters'],0)


if __name__=='__main__':unittest.main()
