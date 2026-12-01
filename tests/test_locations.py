import unittest
from unittest.mock import patch
import pandas as pd
from src.prepare_locations import prepare
from src.geocode import GeocodeResult

class LocationsTests(unittest.TestCase):
    def test_match_quality_no_centroids_and_numeric_streets(self):
        d=pd.DataFrame({'id':['a','b','c','d'],'date_reported':['1995-01-01']*4,'nibrs_offense':['Robbery']*4,'anonymizedaddress':['2600 56TH ST','100 MAIN ST','REDACTED','E 4TH ST & ROSWELL AV']})
        cache={a:GeocodeResult(a,33.78,-118.15,'Match','Exact',a) for a in ['2600 56TH ST','E 4TH ST & ROSWELL AV']}
        cache['100 MAIN ST']=GeocodeResult('100 MAIN ST',33.78,-118.15,'Tie','','')
        with patch('src.prepare_locations.geocode_addresses',return_value=cache) as call:
            out=prepare(d)
        self.assertEqual(out.is_geocoded.tolist(),[True,False,False,True])
        self.assertTrue(out.loc[[1,2],'lat'].isna().all())
        self.assertNotIn('REDACTED',call.call_args.args[0])
        self.assertIn('Intersection',out.loc[3,'location_precision'])
    def test_invalid_input_never_sends(self):
        d=pd.DataFrame({'id':[''],'date_reported':['bad'],'nibrs_offense':['Robbery'],'anonymizedaddress':['100 MAIN ST']})
        with patch('src.prepare_locations.geocode_addresses') as call:
            with self.assertRaises(ValueError):prepare(d)
            call.assert_not_called()

if __name__=='__main__':unittest.main()
