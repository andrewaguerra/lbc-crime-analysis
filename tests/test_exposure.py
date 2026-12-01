import unittest
import pandas as pd
from shapely.geometry import box, mapping
from src.exposure import analyze_census, METHODS
from src.hotspots import bounds, normalize


def fixture():
    features, records = [], []
    for i, (n, denominator) in enumerate([(10, 100), (20, 1000), (0, 1000), (0, 1000)]):
        a, b = bounds(i+4, 6)
        features.append(dict(type='Feature', geometry=mapping(box(a[1], a[0], b[1], b[0])),
            properties=dict(GEOID=str(i), housing=denominator, housing_moe=10,
                            population=denominator, population_moe=10, study_fraction=1)))
        for j in range(n):
            records.append(dict(id=f'{i}-{j}', date_reported='2026-03-01', lat=(a[0]+b[0])/2,
                lon=(a[1]+b[1])/2, nibrs_offense='Burglary - Residential', is_geocoded=True))
    return normalize(pd.DataFrame(records)), dict(type='FeatureCollection', features=features)


class ExposureTests(unittest.TestCase):
    def setUp(self):
        self.data, self.geo = fixture()
        self.boundary = box(-118.27, 33.70, -118.06, 33.90)

    def run_analysis(self, **kwargs):
        return analyze_census(self.data, (2026, 2027), ['Burglary - Residential'],
                              self.geo, self.boundary, 'Homes · residential burglary', **kwargs)

    def test_denominator_changes_ranking_and_zero_incident_tracts_enter_reference(self):
        tracts, stats = self.run_analysis(threshold=2)
        self.assertEqual(stats['matched'], 30)
        self.assertAlmostEqual(stats['reference_per_1000'], 30/3100*1000)
        self.assertEqual(tracts.loc[tracts.cluster.ge(0), 'geoid'].tolist(), ['0'])
        self.assertEqual(tracts.incidents.tolist(), [10, 20, 0, 0])
        self.assertEqual(tracts.rate.tolist(), [100, 20, 0, 0])
        self.assertTrue(((tracts.score-1).abs() < (tracts.raw_score-1).abs()).all())

    def test_excluded_denominators_do_not_enter_reference(self):
        self.geo['features'][1]['properties']['study_fraction'] = .5
        self.geo['features'][2]['properties']['housing_moe'] = 600
        self.geo['features'][3]['properties']['housing'] = 0
        tracts, stats = self.run_analysis()
        self.assertEqual(stats['matched'], 10)
        self.assertEqual(stats['eligible_tracts'], 1)
        self.assertEqual(stats['reference_per_1000'], 100)
        self.assertTrue(tracts.loc[1:, 'score'].isna().all())
        self.assertEqual(stats['clusters'], 0)

    def test_boundary_location_counted_once_and_outside_city_removed(self):
        a, b = bounds(4, 6)
        self.data.loc[0, 'lon'] = b[1]
        self.data.loc[1, ['lon', 'lat']] = [-118.269, 33.701]
        self.boundary = box(-118.26, 33.71, -118.06, 33.90)
        _, stats = self.run_analysis()
        self.assertEqual(stats['matched'], 29)
        self.assertEqual(stats['inside'], 29)

    def test_historical_and_mismatched_offense_rejected(self):
        with self.assertRaisesRegex(ValueError, 'historical exposure'):
            analyze_census(self.data, (1990, 2000), [], self.geo, self.boundary, next(iter(METHODS)))
        with self.assertRaisesRegex(ValueError, 'only supports'):
            analyze_census(self.data, (2026, 2027), ['Robbery'], self.geo, self.boundary, 'Homes · residential burglary')

    def test_empty_offenses_and_neighborhood_label_invariance(self):
        first, _ = self.run_analysis()
        self.data['neighborhood'] = 'An unrelated label'
        second, _ = self.run_analysis()
        pd.testing.assert_frame_equal(first, second)
        tracts, stats = analyze_census(self.data, (2026, 2027), [], self.geo, self.boundary, 'Homes · residential burglary')
        self.assertEqual(stats['clusters'], 0)
        self.assertTrue(tracts.score.eq(0).all())


if __name__ == '__main__':
    unittest.main()
