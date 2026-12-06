"""Tests of event provenance, denominator isolation and unchanged algorithm replay."""
import copy
import unittest

from common import D, canon, digest, filehash, read, rows
from build_grouping import SOURCE, IDENTITY_FIELDS, event_identity, load_algorithm, normalize


class GroupingDatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source_hash = filehash(SOURCE)
        cls.source = read(SOURCE)
        cls.events = cls.source['events']
        cls.normalized = rows(D / 'data/grouping_events_v1.jsonl')
        cls.lineage = read(D / 'lineage/GROUPING_LINEAGE.json')
        cls.result = read(D / 'evaluation/GROUPING_RESULTS.json')

    def test_counts_use_events_not_trajectories(self):
        self.assertEqual(len(self.events), 103)
        self.assertEqual(len(self.normalized), 102)
        self.assertEqual(self.result['denominators']['unique_events'], 102)
        self.assertTrue(self.lineage['not_combined_with_trajectory_denominators'])
        self.assertNotIn('split', self.normalized[0])

    def test_all_raw_indices_map_exactly_once(self):
        mapping = self.lineage['rows']
        self.assertEqual([r['source_index_zero_based'] for r in mapping], list(range(103)))
        self.assertEqual(len({r['canonical_event_id'] for r in mapping}), 102)
        by_id = {r['event_id']: r for r in self.normalized}
        for row in mapping:
            original = self.events[row['source_index_zero_based']]
            self.assertEqual(original, by_id[row['canonical_event_id']]['raw_event'])
            self.assertEqual(row['source_event_sha256'], digest(original))

    def test_source_rows_preserved_with_identity_and_hash(self):
        for row in self.normalized:
            self.assertEqual(row['origin'], 'legacy_controlled_synthetic')
            p = row['provenance']
            self.assertEqual(p['source_file_sha256'], self.source_hash)
            self.assertEqual(p['source_event_sha256'], digest(row['raw_event']))
            self.assertEqual(p['identity_fields'], list(IDENTITY_FIELDS))
            for index in p['source_indices_zero_based']:
                self.assertEqual(self.events[index], row['raw_event'])

    def test_normalize_is_deterministic_and_does_not_mutate(self):
        before = copy.deepcopy(self.events)
        a, ma = normalize(self.events, self.source_hash)
        b, mb = normalize(self.events, self.source_hash)
        self.assertEqual(a, b)
        self.assertEqual(ma, mb)
        self.assertEqual(a, self.normalized)
        self.assertEqual(before, self.events)

    def test_conflicting_identity_raises(self):
        event = copy.deepcopy(self.events[0])
        changed = copy.deepcopy(event)
        changed['severity'] = 5
        with self.assertRaisesRegex(ValueError, 'conflicting_event_identity'):
            normalize([event, changed], self.source_hash)

    def test_identical_duplicate_is_one_event(self):
        event = copy.deepcopy(self.events[0])
        data, mapping = normalize([event, copy.deepcopy(event)], self.source_hash)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['provenance']['source_indices_zero_based'], [0, 1])
        self.assertEqual(mapping[0]['canonical_event_id'], mapping[1]['canonical_event_id'])

    def test_unchanged_algorithm_matches_historical_result(self):
        analyze = load_algorithm()
        output = analyze(copy.deepcopy(self.events))
        self.assertEqual(canon(output), canon(self.source['candidate']))
        self.assertEqual(len(output), 3)
        self.assertTrue(all(r['rootCause'] is None for r in output))
        self.assertEqual(canon(output), canon(self.result['original_103_record_replay']))

    def test_unique_replay_denominators_and_source_unchanged(self):
        groups = self.result['unique_102_event_replay']
        self.assertEqual(sum(r['uniqueEvents'] for r in groups), 102)
        self.assertEqual(sum(r['rawEvents'] for r in groups), 102)
        self.assertEqual(sum(r['rawEvents'] for r in self.result['original_103_record_replay']), 103)
        self.assertTrue(all(self.result['checks'].values()))
        self.assertEqual(filehash(SOURCE), self.source_hash)
        self.assertEqual(self.result['offline_network_requests'], 0)
        self.assertEqual(self.result['model_inference_calls'], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
