import unittest
import pandas as pd
from src.hotspots import normalize, analyze, exposure_frame, bounds, PROPERTY

def incidents():
    records=[]
    for x,n in [(1,10),(2,10),(8,2)]:
        a,b=bounds(x,1)
        for i in range(n):
            records.append(dict(id=f'{x}-{i}',date_reported='1990-01-01',lat=(a[0]+b[0])/2,lon=(a[1]+b[1])/2,nibrs_offense=PROPERTY[0],is_geocoded=True))
    return normalize(pd.DataFrame(records))

class HotspotsTests(unittest.TestCase):
    def test_adjacent_cells_cluster_without_labels(self):
        cells,meta=analyze(incidents(),(1990,1991),PROPERTY,threshold=1.1)
        self.assertEqual(meta['clusters'],1)
        self.assertEqual(cells.cluster.tolist(),[0,0,-1])
    def test_exposure_changes_hotspot(self):
        e=exposure_frame(pd.DataFrame({'x':[1,2,8,9],'y':[1]*4,'year':[1990]*4,'pedestrian_visits':[10000,10000,10,10000]}))
        cells,_=analyze(incidents(),(1990,1991),PROPERTY,e,True,1.5,1)
        self.assertEqual(cells.loc[cells.cluster.ge(0),'x'].tolist(),[8])
        self.assertEqual(cells.loc[cells.x.eq(9),'incidents'].iloc[0],0)
    def test_missing_exposure_and_partial_period_blocked(self):
        with self.assertRaises(ValueError): analyze(incidents(),(1990,2000),PROPERTY,adjusted=True)
        e=exposure_frame(pd.DataFrame({'x':[1],'y':[1],'year':[1990],'pedestrian_visits':[100]}))
        with self.assertRaises(ValueError): analyze(incidents(),(1990,2000),PROPERTY,e,True)
    def test_decade_boundary_and_fallback(self):
        d=incidents(); d.loc[0,'year']=2000; d.loc[1,'is_geocoded']=False
        _,meta=analyze(d,(1990,2000),PROPERTY)
        self.assertEqual(meta['selected'],21); self.assertEqual(meta['located'],20)
    def test_duplicate_exposure_rejected(self):
        with self.assertRaises(ValueError): exposure_frame(pd.DataFrame({'x':[1,1],'y':[1,1],'year':[1990,1990],'pedestrian_visits':[1,2]}))

if __name__=='__main__': unittest.main()
