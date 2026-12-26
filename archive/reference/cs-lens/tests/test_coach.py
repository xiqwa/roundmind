import copy
import json
import unittest
from pathlib import Path

from cslens.coach import diagnose, weighted_median, player_weight


class CoachTests(unittest.TestCase):
    def test_star_weights_change_reference(self):
        self.assertEqual(player_weight('ZywOo'), 2.0)
        self.assertEqual(player_weight('m0NESY'), 1.5)
        self.assertEqual(player_weight('unranked'), 1.0)
        self.assertEqual(weighted_median([(1, 1), (3, 1)]), 2)
        self.assertEqual(weighted_median([(1, 1), (3, 2)]), 3)

    def test_extra_maps_do_not_multiply_player_influence(self):
        ref = copy.deepcopy(self.data)
        ref['meta']['file'] = 'synthetic-fixture'
        p = copy.deepcopy(ref['players'][0])
        p['name'] = 'ZywOo'
        ref['players'] = [p]
        profile = diagnose(self.data, [('a', ref), ('b', copy.deepcopy(ref))])['players'][0]
        row = next(r for r in profile['metrics'] if r['key'] == 'utility.flash_eff')
        self.assertEqual(row['distinct_players'], 1)
        self.assertEqual(sum(c['weight'] for c in row['contributors']), 2.0)

    def setUp(self):
        self.data = json.loads((Path(__file__).resolve().parents[1] / 'out/test_demo/analysis.json').read_text(encoding='utf-8'))

    def test_no_reference_does_not_invent_baseline(self):
        profiles = diagnose(self.data)['players']
        self.assertEqual(len(profiles), 10)
        self.assertTrue(all(r['reference'] is None for p in profiles for r in p['metrics']))
        self.assertTrue(all(not p['priorities'] for p in profiles))

    def test_matching_and_missing_values(self):
        reference = copy.deepcopy(self.data)
        reference['meta']['file'] = 'synthetic-fixture.dem'
        reference['players'] = [copy.deepcopy(self.data['players'][0])]
        reference['players'][0]['utility']['flash_eff'] = 2.0
        result = diagnose(self.data, [('synthetic test fixture', reference)])['players'][0]
        row = next(r for r in result['metrics'] if r['key'] == 'utility.flash_eff')
        self.assertEqual(row['reference'], 2.0)
        self.assertEqual(row['samples'], 1)
        self.assertEqual(row['status'], '优先复查')
        reference['meta']['map'] = 'de_nuke'
        self.assertFalse(diagnose(self.data, [('test', reference)])['players'][0]['reference_sources'])

    def test_self_comparison_excluded(self):
        self.assertFalse(diagnose(self.data, [('self', self.data)])['players'][0]['reference_sources'])
