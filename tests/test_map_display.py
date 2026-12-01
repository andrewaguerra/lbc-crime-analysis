import json
import unittest
from pathlib import Path
import pandas as pd
from shapely.geometry import shape,box
from src.map_views import cluster_layer,new_map,geography,street_layer,readable_popup
from src.hotspots import bounds

class MapDisplayTests(unittest.TestCase):
    def test_connected_cells_render_one_shape(self):
        a,b=bounds(2,2);boundary=box(-119,33,-117,35)
        m=new_map(boundary)
        cells=pd.DataFrame({'x':[2,3],'y':[2,2],'cluster':[0,0],'incidents':[8,12],'score':[2.,3.]})
        cluster_layer(m,cells,boundary,'1990–1999','#9638ef',.6,False)
        group=next(c for c in m._children.values() if getattr(c,'layer_name','')=='1990–1999 hotspots')
        self.assertEqual(len(group._children),1)
        html=m.get_root().render()
        self.assertIn('20 incidents',html)
        self.assertIn('keepInView',html)
        self.assertIn('maxHeight',html)
    def test_streets_clipped_and_labels_present(self):
        _,_,b=geography();m=new_map(b);street_layer(m)
        html=m.get_root().render()
        for name in ['Atlantic Ave','Pacific Coast Hwy','Ocean Blvd']:self.assertIn(name,html)
        geo=json.loads((Path(__file__).resolve().parent.parent/'data/major_streets.geojson').read_text())
        for f in geo['features']:self.assertLess(shape(f['geometry']).difference(b.buffer(1e-9)).length,1e-8)

if __name__=='__main__':unittest.main()
