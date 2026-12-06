import copy
import hashlib
import unittest
from pathlib import Path

from failure_analysis import build_report, to_events


def node(nid, role, seq, call=None, content='', arguments=None, **extra):
    return {'id': nid, 'role': role, 'sequence': seq, 'toolCallId': call,
            'toolName': 'orders.lookup', 'toolSource': 'mcp', 'content': content,
            'arguments': arguments, 'error': None, 'traceId': None, **extra}


def fixture(run='run1', case='case1', complete=False):
    t = {'schemaVersion': 1, 'trajectoryId': 'trajectory-' + run, 'inputDigest': 'digest-' + run,
         'scope': {'runId': run, 'caseId': case, 'threadId': None},
         'coverage': {'source': 'database_messages', 'complete': complete, 'warnings': []},
         'evaluation': {'status': 'failed'},
         'nodes': [node('call', 'call', 0, 'c1', arguments='{"id":1}'),
                   node('result', 'tool', 1, 'c1', content='{"success":false,"message":"service unavailable"}')]}
    observation = {'category': 'observed_execution_failure', 'claimLevel': 'observation',
                   'moduleId': None, 'nodeId': 'result', 'summary': 'Local failure; owner unknown',
                   'evidenceRefs': [{'nodeId': 'result', 'field': 'content', 'quote': 'service unavailable'}]}
    review = {'candidateIndex': 0, 'candidate': {'summary': 'Unconfirmed local failure'},
              'existence': 'valid', 'source': 'known_with_partial_trace', 'localSupport': 'supported',
              'causalSupport': 'insufficient', 'global': copy.deepcopy(t['coverage']), 'decision': 'supported',
              'observations': [copy.deepcopy(observation)], 'issues': []}
    d = {'schemaVersion': 1, 'trajectoryId': t['trajectoryId'], 'scope': copy.deepcopy(t['scope']),
         'inputDigest': t['inputDigest'], 'jobExecution': {'status': 'completed'},
         'observations': [observation], 'audit': {'reviewVersion': 2, 'engine': 'five_dimensions', 'reviews': [review]}}
    return t, d


class FailureAnalysisTests(unittest.TestCase):
    def combined_reference_fixture(self):
        t, d = fixture()
        t['nodes'][1]['error'] = {'message': 'service unavailable'}
        second = copy.deepcopy(d['observations'][0])
        second['evidenceRefs'] = [{'nodeId': 'result', 'field': 'error', 'quote': 'service unavailable'}]
        review = copy.deepcopy(d['audit']['reviews'][0])
        review['candidateIndex'] = 1
        review['observations'] = [second]
        d['audit']['reviews'].append(review)
        d['observations'][0]['evidenceRefs'] += second['evidenceRefs']
        return t, d

    def test_supported_reviews_can_jointly_justify_merged_references(self):
        t, d = self.combined_reference_fixture()
        result = to_events(t, d)
        self.assertEqual(len(result['events']), 1)
        self.assertEqual(len(result['events'][0]['evidenceRefs']), 2)
        self.assertEqual(result['skipped'], [])

    def test_actual_review_producer_union_is_accepted(self):
        import adapter
        from review_five_dimensions import review_observations
        from test_adapter import payload, tools
        t = payload(tools())
        t['nodes'][1]['error'] = {'message': 'service unavailable'}
        a = copy.deepcopy(adapter.analyze(t)['observations'][0])
        b = copy.deepcopy(a)
        a['evidenceRefs'] = [{'nodeId': 'result', 'field': 'content', 'quote': 'service unavailable'}]
        b['evidenceRefs'] = [{'nodeId': 'result', 'field': 'error', 'quote': 'service unavailable'}]
        reviewed = review_observations(t, [a, b])
        d = adapter.base_result(t)
        d['observations'] = reviewed['observations']
        d['audit'] = {'reviewVersion': 2, 'engine': 'five_dimensions', 'reviews': reviewed['reviews']}
        self.assertEqual(len(d['observations']), 1)
        self.assertEqual(len(d['observations'][0]['evidenceRefs']), 2)
        self.assertEqual(len(to_events(t, d)['events']), 1)

    def test_rejected_review_cannot_supply_missing_union_reference(self):
        t, d = self.combined_reference_fixture()
        d['audit']['reviews'][1]['decision'] = 'needs_review'
        self.assertFalse(to_events(t, d)['events'])
        self.assertEqual(to_events(t, d)['skipped'][0]['code'], 'accepted_review_reference_missing')

    def test_different_fact_cannot_supply_union_reference(self):
        for field, value in [('nodeId', 'other-result'), ('summary', 'Different bounded fact'), ('category', 'external_timeout')]:
            t, d = self.combined_reference_fixture()
            d['audit']['reviews'][1]['observations'][0][field] = value
            self.assertFalse(to_events(t, d)['events'])
            self.assertEqual(to_events(t, d)['skipped'][0]['code'], 'accepted_review_reference_missing')

    def test_supported_partial_evidence_produces_local_event(self):
        t, d = fixture()
        before = copy.deepcopy([t, d])
        result = to_events(t, d)
        self.assertEqual(len(result['events']), 1)
        e = result['events'][0]
        self.assertEqual(e['nodeId'], 'result')
        self.assertIsNone(e['environment'])
        self.assertIsNone(e['recovered'])
        self.assertFalse(e['severityKnown'])
        self.assertIsNone(e['rootCause'])
        self.assertIsNone(e['moduleId'])
        self.assertEqual([t, d], before)

    def test_old_result_is_explicitly_legacy_unreviewed(self):
        t, d = fixture(); d.pop('audit')
        result = to_events(t, d)
        self.assertEqual(result['events'], [])
        self.assertEqual(result['skipped'][0]['code'], 'legacy_unreviewed')

    def test_rejected_review_cannot_enter_events(self):
        t, d = fixture(); d['audit']['reviews'][0]['decision'] = 'needs_review'
        result = to_events(t, d)
        self.assertFalse(result['events'])
        report = build_report([{'trajectory': t, 'diagnostic': d}])
        self.assertEqual(report['summary']['uniqueEvents'], 0)
        self.assertEqual(report['auditIndex'][0]['audit'], d['audit'])

    def test_forged_or_unknown_observation_is_not_supported(self):
        for key, value in [('category', 'external_timeout'), ('moduleId', 'L2.2'), ('claimLevel', 'root_cause')]:
            t, d = fixture(); d['observations'][0][key] = value
            self.assertFalse(to_events(t, d)['events'])

    def test_identity_or_execution_mismatch_is_error(self):
        t, d = fixture(); d['inputDigest'] = 'different'
        self.assertEqual(to_events(t, d)['errors'][0]['code'], 'diagnostic_identity_or_execution_mismatch')
        t, d = fixture(); d['jobExecution']['status'] = 'failed'
        self.assertFalse(to_events(t, d)['events'])

    def test_invalid_quote_cannot_be_saved_by_review_flag(self):
        t, d = fixture()
        d['observations'][0]['evidenceRefs'][0]['quote'] = 'invented'
        d['audit']['reviews'][0]['observations'] = copy.deepcopy(d['observations'])
        self.assertFalse(to_events(t, d)['events'])

    def test_current_success_with_historical_failure_is_not_event(self):
        t, d = fixture(); t['nodes'][1]['content'] = '{"success":true,"history":{"success":false,"message":"service unavailable"}}'
        self.assertFalse(to_events(t, d)['events'])

    def test_missing_or_ambiguous_call_is_not_event(self):
        t, d = fixture(); t['nodes'].pop(0)
        self.assertFalse(to_events(t, d)['events'])
        t, d = fixture(); extra = copy.deepcopy(t['nodes'][0]); extra['id'] = 'call2'; t['nodes'].append(extra)
        self.assertFalse(to_events(t, d)['events'])

    def test_cross_scope_node_rejected(self):
        t, d = fixture(); t['nodes'][1]['scope'] = {'caseId': 'foreign'}
        self.assertFalse(to_events(t, d)['events'])

    def test_recovery_requires_same_tool_and_arguments(self):
        t, d = fixture()
        t['nodes'] += [node('retry', 'call', 2, 'c2', arguments='{"id":1}'),
                       node('ok', 'tool', 3, 'c2', content='{"success":true}')]
        self.assertTrue(to_events(t, d)['events'][0]['recovered'])
        t['nodes'][-2]['arguments'] = '{"id":2}'
        self.assertIsNone(to_events(t, d)['events'][0]['recovered'])
        t['nodes'][-2]['arguments'] = '{"id":1}'
        t['nodes'][-2]['toolName'] = t['nodes'][-1]['toolName'] = 'unrelated.query'
        self.assertIsNone(to_events(t, d)['events'][0]['recovered'])

    def test_conflicting_retry_results_do_not_prove_recovery(self):
        t, d = fixture()
        t['nodes'] += [node('retry', 'call', 2, 'c2', arguments='{"id":1}'),
                       node('ok', 'tool', 3, 'c2', content='{"success":true}'),
                       node('contradiction', 'tool', 4, 'c2', content='{"success":false}')]
        self.assertIsNone(to_events(t, d)['events'][0]['recovered'])

    def test_boolean_and_numeric_arguments_are_not_same_recovery_target(self):
        t, d = fixture()
        t['nodes'][0]['arguments'] = '{"id":true,"nested":{"flag":false}}'
        t['nodes'] += [node('retry', 'call', 2, 'c2', arguments='{"id":1,"nested":{"flag":0}}'),
                       node('ok', 'tool', 3, 'c2', content='{"success":true}')]
        self.assertIsNone(to_events(t, d)['events'][0]['recovered'])
        t['nodes'][-2]['arguments'] = '{"nested":{"flag":false},"id":true}'
        self.assertTrue(to_events(t, d)['events'][0]['recovered'])

    def test_integer_and_decimal_arguments_remain_conservatively_distinct(self):
        t, d = fixture()
        t['nodes'] += [node('retry', 'call', 2, 'c2', arguments='{"id":1.0}'),
                       node('ok', 'tool', 3, 'c2', content='{"success":true}')]
        self.assertIsNone(to_events(t, d)['events'][0]['recovered'])

    def test_malformed_report_item_is_an_error_not_a_crash(self):
        r = build_report([{'trajectory': ['bad'], 'diagnostic': ['bad']}])
        self.assertEqual(r['summary']['uniqueEvents'], 0)
        self.assertEqual(r['errors'][0]['code'], 'invalid_input')

    def test_invalid_sequence_is_reported(self):
        t, d = fixture(); t['nodes'][1]['sequence'] = 'invalid'
        self.assertEqual(to_events(t, d)['errors'][0]['code'], 'invalid_nodes')

    def test_same_failure_observation_and_repeated_jobs_deduplicate(self):
        t, d = fixture(); d['observations'] += copy.deepcopy(d['observations'])
        self.assertEqual(len(to_events(t, d)['events']), 1)
        report = build_report([{'trajectory': t, 'diagnostic': d, 'jobId': 'j1'}, {'trajectory': t, 'diagnostic': d, 'jobId': 'j2'}])
        self.assertEqual(report['summary']['rawAcceptedEvents'], 2)
        self.assertEqual(report['summary']['uniqueEvents'], 1)
        self.assertEqual(report['summary']['duplicateAcceptedEvents'], 1)
        self.assertEqual(len(report['auditIndex']), 2)

    def test_missing_environment_is_conservatively_isolated(self):
        a, ad = fixture('r1'); b, bd = fixture('r2')
        report = build_report([{'trajectory': a, 'diagnostic': ad}, {'trajectory': b, 'diagnostic': bd}])
        self.assertEqual(report['summary']['patterns'], 2)
        report = build_report([{'trajectory': a, 'diagnostic': ad}, {'trajectory': b, 'diagnostic': bd}], 'isolated-local')
        self.assertEqual(report['summary']['patterns'], 1)
        self.assertEqual(report['summary']['executionTasks'], 2)
        self.assertEqual(report['summary']['distinctBusinessCaseIds'], 1)

    def test_unknown_recovery_not_counted_as_known_failure(self):
        t, d = fixture()
        r = build_report([{'trajectory': t, 'diagnostic': d}])
        self.assertEqual(r['groups'][0]['unknownRecoveryEvents'], 1)
        self.assertIsNone(r['groups'][0]['knownRecoveryRate'])

    def test_conflicting_event_is_quarantined(self):
        t, d = fixture(); t2 = copy.deepcopy(t); t2['evaluation']['status'] = 'passed'
        r = build_report([{'trajectory': t, 'diagnostic': d}, {'trajectory': t2, 'diagnostic': d}])
        self.assertEqual(r['summary']['uniqueEvents'], 0)
        self.assertEqual(r['summary']['conflictingAcceptedEvents'], 2)
        self.assertEqual(r['summary']['duplicateAcceptedEvents'], 0)

    def test_production_grouping_is_verbatim_snapshot(self):
        here = Path(__file__).resolve().parent
        source = here.parents[2] / 'diagnostics/vnext/grouping.py'
        self.assertEqual(hashlib.sha256((here / 'grouping.py').read_bytes()).hexdigest(), hashlib.sha256(source.read_bytes()).hexdigest())


if __name__ == '__main__':
    unittest.main(verbosity=2)
