import unittest
from pathlib import Path
import pandas as pd
from src.hotspots import analyze, PROPERTY
from src.map_views import geography,new_map,neighborhood_layer,district_layer
from test_hotspots import incidents

ROOT=Path(__file__).resolve().parent.parent
class HistoryMapTests(unittest.TestCase):
    def test_all_decades_agency_exact(self):
        d=pd.read_csv(ROOT/'data/historical/doj_long_beach.csv')
        self.assertEqual(len(d),30)
        self.assertEqual(set(d.Year),set(range(1990,2020)))
        self.assertEqual(set(d.NCICCode),{'Long Beach'})
        self.assertTrue((d.Property_sum==d.Burglary_sum+d.VehicleTheft_sum+d.LTtotal_sum).all())
    def test_district_rows_reconcile(self):
        from src.historical import COLUMNS
        d=pd.read_csv(ROOT/'data/historical/district_annual.csv')
        self.assertEqual(set(d.year),set(range(2013,2020)))
        self.assertFalse(d.duplicated(['year','district']).any())
        self.assertTrue((d[COLUMNS[:13]].sum(axis=1)==d.part1).all())
    def test_neighborhood_names_cannot_change_clusters(self):
        d=incidents();a,_=analyze(d,(1990,1991),PROPERTY)
        d['neighborhood']='arbitrary label';b,_=analyze(d,(1990,1991),PROPERTY)
        pd.testing.assert_frame_equal(a,b)
    def test_map_has_no_basemap_and_has_popups(self):
        n,g,b=geography();m=new_map(b)
        d=incidents();d['neighborhood']='Downtown'
        neighborhood_layer(m,n,d,'1990–1999',True)
        html=m.get_root().render()
        self.assertNotIn('L.tileLayer(',html)
        self.assertIn('bindPopup',html)
        self.assertIn('Neighborhood labels do not enter clustering',html)

if __name__=='__main__':unittest.main()
