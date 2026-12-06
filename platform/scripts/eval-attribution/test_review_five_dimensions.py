import ast
import copy
import hashlib
import inspect
import json
from pathlib import Path
import unittest

import review_five_dimensions as review


def node(ident, role, sequence, **values):
    return dict(id=ident, role=role, sequence=sequence, content='', error=None,
                toolCallId='tc', toolSource='mcp', toolName='orders.lookup', **values)


def trajectory():
    call = node('c', 'call', 0)
    result = node('r', 'tool', 1)
    result['content'] = json.dumps({'success': False, 'message': 'service unavailable'})
    result['error'] = {'message': 'service unavailable'}
    return {'scope': {'runId': 'run', 'caseId': 'case'}, 'inputDigest': 'digest',
            'trajectoryId': 'trace', 'nodes': [call, result],
            'coverage': {'source': 'database_messages', 'complete': False,
                         'warnings': ['provider_request_payload_unavailable']}}


def candidate(**changes):
    c = {'category': 'external_transport', 'moduleId': None,
         'claimLevel': 'observation', 'summary': 'Untrusted candidate explanation',
         'evidenceRefs': [{'nodeId': 'r', 'field': 'content', 'quote': 'service unavailable'}]}
    c.update(changes)
    return c


class FiveDimensionTests(unittest.TestCase):
    def run_review(self, t=None, candidates=None):
        t = trajectory() if t is None else t
        return review.review_observations(t, [candidate()] if candidates is None else candidates)

    def test_incomplete_global_but_short_local_quote_supported(self):
        result = self.run_review()
        self.assertEqual(len(result['observations']), 1)
        audit = result['reviews'][0]
        self.assertEqual(audit['existence'], 'valid')
        self.assertEqual(audit['source'], 'known_with_partial_trace')
        self.assertEqual(audit['localSupport'], 'supported')
        self.assertEqual(audit['causalSupport'], 'insufficient')
        self.assertEqual(audit['global'], trajectory()['coverage'])
        self.assertFalse(audit['global']['complete'])

    def test_bounded_fact_does_not_adopt_subtype_or_summary(self):
        result = self.run_review(candidates=[candidate(category='invented_responsible_module', summary='Planner caused final task failure')])
        o = result['observations'][0]
        self.assertEqual(o['category'], 'observed_execution_failure')
        self.assertIsNone(o['moduleId'])
        self.assertEqual(o['claimLevel'], 'observation')
        self.assertNotIn('Planner', o['summary'])
        self.assertNotIn('final task', o['summary'])

    def test_legacy_candidate_metadata_is_audited_without_authorizing_its_status(self):
        c = candidate(status='resolved', reasonCodes=['model_says_verified'])
        r = self.run_review(candidates=[c])
        self.assertEqual(len(r['observations']), 1)
        self.assertNotIn('status', r['observations'][0])
        self.assertNotIn('reasonCodes', r['observations'][0])
        self.assertEqual(r['reviews'][0]['candidate'], c)
        self.assertEqual(r['reviews'][0]['causalSupport'], 'insufficient')

    def test_late_invalid_reference_cannot_leave_earlier_fact(self):
        c = candidate()
        c['evidenceRefs'].append({'nodeId': 'missing', 'field': 'content', 'quote': 'failure'})
        result = self.run_review(candidates=[c])
        self.assertEqual(result['observations'], [])
        self.assertEqual(result['reviews'][0]['observations'], [])
        self.assertEqual(result['reviews'][0]['existence'], 'invalid')

    def test_unquoted_error_cannot_support_content_claim(self):
        t = trajectory()
        t['nodes'][1]['content'] = 'no timeout occurred'
        c = candidate(evidenceRefs=[{'nodeId': 'r', 'field': 'content', 'quote': 'timeout'}])
        self.assertEqual(self.run_review(t, [c])['observations'], [])
        c['evidenceRefs'] = [{'nodeId': 'r', 'field': 'error', 'quote': 'service unavailable'}]
        self.assertEqual(len(self.run_review(t, [c])['observations']), 1)

    def test_nested_history_failure_is_not_current_failure(self):
        t = trajectory()
        t['nodes'][1].update(content=json.dumps({'success': True, 'history': {'success': False, 'message': 'service unavailable'}}), error=None)
        self.assertEqual(self.run_review(t)['observations'], [])

    def test_current_success_and_error_conflict_is_not_supported(self):
        t = trajectory()
        t['nodes'][1]['content'] = json.dumps({'success': True, 'data': {'state': 'ok'}})
        c = candidate(evidenceRefs=[{'nodeId': 'r', 'field': 'error', 'quote': 'service unavailable'}])
        result = self.run_review(t, [c])
        self.assertEqual(result['observations'], [])
        self.assertIn('conflicting_success_and_error', result['reviews'][0]['issues'])

    def test_scope_mismatch_rejects_every_fact_in_candidate(self):
        t = trajectory()
        t['nodes'][0]['scope'] = {'caseId': 'foreign'}
        result = self.run_review(t)
        self.assertEqual(result['observations'], [])
        self.assertIn('scope_mismatch', result['reviews'][0]['issues'])

    def test_candidate_identity_mismatch(self):
        for change in ({'scope': {'caseId': 'foreign'}}, {'inputDigest': 'wrong'}, {'trajectoryId': 'wrong'}):
            with self.subTest(change=change):
                result = self.run_review(candidates=[candidate(**change)])
                self.assertEqual(result['observations'], [])
                self.assertIn('candidate_identity_mismatch', result['reviews'][0]['issues'])

    def test_unknown_source_wrong_tool_and_ambiguous_calls_rejected(self):
        t = trajectory()
        variations = []
        unknown = copy.deepcopy(t); unknown['nodes'][1]['toolSource'] = 'unknown'; variations.append(unknown)
        tool = copy.deepcopy(t); tool['nodes'][1]['toolName'] = 'other.lookup'; variations.append(tool)
        before = copy.deepcopy(t); before['nodes'][1]['sequence'] = 0; before['nodes'][0]['sequence'] = 2; variations.append(before)
        duplicate = copy.deepcopy(t); duplicate['nodes'].append({**duplicate['nodes'][0], 'id': 'c2', 'sequence': 2}); variations.append(duplicate)
        for variant in variations:
            with self.subTest(variant=variant):self.assertEqual(self.run_review(variant)['observations'], [])

    def test_conflicting_results_reject_but_identical_duplicates_keep_node_identity(self):
        t = trajectory()
        t['nodes'].append({**copy.deepcopy(t['nodes'][1]), 'id': 'r2', 'sequence': 2})
        c = candidate()
        c['evidenceRefs'].append({'nodeId': 'r2', 'field': 'content', 'quote': 'service unavailable'})
        result = self.run_review(t, [c])
        # Different node ids are retained for traceability, though same Call.
        self.assertEqual(len(result['observations']), 2)
        t['nodes'][2]['content'] = json.dumps({'success': True, 'data': {}})
        self.assertEqual(self.run_review(t, [c])['observations'], [])

    def test_root_and_module_claims_do_not_remove_other_candidates(self):
        cs = [candidate(claimLevel='root_cause'), candidate(moduleId='L2.2'), candidate(claimLevel='impact_hypothesis'), candidate()]
        result = self.run_review(candidates=cs)
        self.assertEqual(len(result['observations']), 1)
        self.assertEqual([len(r['observations']) for r in result['reviews']], [0, 0, 0, 1])
        self.assertEqual([r['decision'] for r in result['reviews']], ['needs_review', 'needs_review', 'needs_review', 'supported'])
        self.assertEqual(result['reviews'][0]['localSupport'], 'supported')
        self.assertEqual(result['reviews'][0]['causalSupport'], 'insufficient')

    def test_runtime_error_field_supports_only_a_local_fact(self):
        t = trajectory(); t['nodes'][1]['role'] = 'assistant'
        c = candidate(evidenceRefs=[{'nodeId': 'r', 'field': 'error', 'quote': 'service unavailable'}])
        self.assertEqual(review.explicit_review(t, c['evidenceRefs'])['observations'], [])
        result = self.run_review(t, [c])
        self.assertEqual(len(result['observations']), 1)
        self.assertEqual(result['reviews'][0]['causalSupport'], 'insufficient')
        self.assertIsNone(result['observations'][0]['moduleId'])
        # The uncited error must not rescue a claim about ordinary content.
        c['evidenceRefs'] = [{'nodeId': 'r', 'field': 'content', 'quote': 'service unavailable'}]
        t['nodes'][1]['content'] = 'A normal answer: service unavailable is a possible error.'
        self.assertFalse(self.run_review(t, [c])['observations'])

    def test_unpaired_known_result_has_local_support_and_missing_request_warning(self):
        t = trajectory();t['nodes'] = t['nodes'][1:]
        result = self.run_review(t)
        self.assertEqual(len(result['observations']), 1)
        self.assertIn('request_record_unavailable_local_only', result['reviews'][0]['issues'])
        self.assertEqual(result['reviews'][0]['causalSupport'], 'insufficient')
        self.assertFalse(review.explicit_review(t, candidate()['evidenceRefs'])['observations'])

    def test_unpaired_result_does_not_override_conflicting_call_identity(self):
        t = trajectory();t['nodes'][0]['toolSource'] = 'builtin'
        self.assertFalse(self.run_review(t)['observations'])

    def test_runtime_error_requires_real_error_message_not_arbitrary_metadata(self):
        t = trajectory();t['nodes'][1].update(role='error', error={'conversionRecord': 'failed'})
        c = candidate(evidenceRefs=[{'nodeId':'r','field':'error','quote':'failed'}])
        self.assertFalse(self.run_review(t, [c])['observations'])

    def test_inputs_and_original_candidate_are_deep_copied(self):
        t = trajectory();cs = [candidate()];before = copy.deepcopy([t, cs])
        result = self.run_review(t, cs)
        self.assertEqual([t, cs], before)
        result['reviews'][0]['candidate']['evidenceRefs'].clear()
        result['reviews'][0]['global']['warnings'].clear()
        self.assertEqual([t, cs], before)

    def test_duplicate_candidates_do_not_duplicate_accepted_event(self):
        result = self.run_review(candidates=[candidate(), candidate(category='external_tool_failure')])
        self.assertEqual(len(result['observations']), 1)
        self.assertEqual(len(result['reviews']), 2)

    def test_invalid_batch_and_ref_shapes(self):
        for value in (None, {}, 'not candidates', [None], [candidate(evidenceRefs=[])], [candidate(evidenceRefs=[{'nodeId':'r','field':'missing','quote':'x'}])]):
            with self.subTest(value=value):self.assertEqual(review.review_observations(trajectory(), value)['observations'], [])

    def test_failure_codes_do_not_become_unproved_subtype_claims(self):
        for code in (429, 503, 'timeout', 'permission_denied'):
            with self.subTest(code=code):
                t = trajectory()
                t['nodes'][1]['content'] = json.dumps({'success': False, 'error': {'code': code}})
                c = candidate(evidenceRefs=[{'nodeId': 'r', 'field': 'content', 'quote': str(code)}])
                result = self.run_review(t, [c])
                self.assertEqual(len(result['observations']), 1)
                self.assertEqual(result['observations'][0]['category'], 'observed_execution_failure')

    def test_recovered_failure_is_only_a_historical_local_observation(self):
        t = trajectory()
        c2 = node('c2', 'call', 2);c2['toolCallId'] = 'retry'
        r2 = node('r2', 'tool', 3);r2.update(toolCallId='retry', content=json.dumps({'success': True, 'data': {'state': 'ok'}}))
        t['nodes'].extend([c2, r2]);t['evaluation'] = {'status': 'passed', 'actual': 'ok'}
        result = self.run_review(t)
        self.assertEqual(len(result['observations']), 1)
        self.assertIsNone(result['observations'][0]['moduleId'])
        self.assertEqual(result['reviews'][0]['causalSupport'], 'insufficient')
        self.assertNotIn('failed task', result['observations'][0]['summary'])

    def test_coverage_is_preserved_without_affecting_local_acceptance(self):
        for complete in (True, False):
            t = trajectory();t['coverage']['complete'] = complete
            result = self.run_review(t)
            self.assertEqual(len(result['observations']), 1)
            self.assertEqual(result['reviews'][0]['global'], t['coverage'])

    def test_reused_sources_are_exactly_frozen(self):
        root = Path(__file__).resolve().parents[3]
        facts = root / review.FACTS_SOURCE
        self.assertEqual(hashlib.sha256(facts.read_bytes()).hexdigest(), review.FACTS_SOURCE_SHA256)
        self.assertEqual(facts.read_bytes(), (Path(__file__).parent / 'evidence_facts.py').read_bytes())
        original = root / review.REVIEW_SOURCE
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), review.REVIEW_SOURCE_SHA256)
        tree = ast.parse(original.read_text(encoding='utf-8'))
        source_func = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'explicit_review')
        copied_func = ast.parse(inspect.getsource(review.explicit_review)).body[0]
        self.assertEqual(ast.dump(source_func, include_attributes=False), ast.dump(copied_func, include_attributes=False))


if __name__ == '__main__':unittest.main()
