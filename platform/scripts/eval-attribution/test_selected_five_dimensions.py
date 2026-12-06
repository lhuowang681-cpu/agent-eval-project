"""Selected five-dimension integration and legacy quality-gate regressions.

The candidate did not satisfy the quality promotion gate. Five dimensions must
be explicitly selected; production retains legacy. Evidence assertions are
unchanged and do not encode a lower quality threshold.
"""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import adapter

HERE = Path(__file__).resolve().parent


def fixture():
    def node(ident, role, sequence, **extras):
        return {
            'id': ident, 'role': role, 'sequence': sequence,
            'content': '', 'sourcePointer': 'messages.' + ident,
            'messageId': ident, 'parentId': None, 'toolCallId': 'tc1',
            'toolSource': 'mcp', 'toolName': 'orders.lookup', 'arguments': None,
            'error': None, 'traceId': None, 'createdAt': None, **extras,
        }
    return {
        'schemaVersion': 1, 'trajectoryId': 'trajectory', 'inputDigest': 'original-digest',
        'scope': {'runId': 'run', 'caseId': 'case', 'topicId': 'topic',
                  'threadId': None, 'operationId': None, 'traceIds': []},
        'nodes': [node('call', 'call', 0, arguments='{"orderId":"A1"}'),
                  node('result', 'tool', 1, content='{"success":false,"message":"service unavailable"}')],
        'coverage': {'source': 'database_messages', 'complete': False,
                     'warnings': ['provider_request_payload_unavailable']},
        'evaluation': {'status': 'failed', 'score': 0, 'task': 'Find order status',
                       'expected': None, 'actual': None, 'criteria': None},
    }


class SelectedFiveDimensionTests(unittest.TestCase):
    def test_selected_five_preserves_partial_local_evidence_without_root_promotion(self):
        request = fixture();before = copy.deepcopy(request)
        result = adapter.analyze_reviewed(request, engine='five_dimensions')
        self.assertEqual(request, before)
        self.assertEqual(result['schemaVersion'], 1)
        self.assertEqual(result['audit']['reviewVersion'], 2)
        self.assertEqual(result['audit']['engine'], 'five_dimensions')
        self.assertEqual(len(result['observations']), 1)
        observed = result['observations'][0]
        self.assertEqual(observed['category'], 'observed_execution_failure')
        self.assertEqual(observed['nodeId'], 'result')
        self.assertIsNone(observed['moduleId'])
        self.assertEqual(observed['claimLevel'], 'observation')
        self.assertIsNone(result['diagnosis']['moduleId'])
        self.assertEqual(result['diagnosis']['status'], 'needs_review')
        self.assertEqual(result['scope'], request['scope'])
        self.assertEqual(result['inputDigest'], request['inputDigest'])
        audit = result['audit']['reviews'][0]
        self.assertEqual(audit['global'], request['coverage'])
        self.assertEqual(audit['localSupport'], 'supported')
        self.assertEqual(audit['causalSupport'], 'insufficient')

    def test_legacy_projection_shape_remains_database_compatible(self):
        result = adapter.analyze_reviewed(fixture(), engine='five_dimensions')
        self.assertEqual(set(result['review']), {'existence', 'support'})
        for dim in ('existence', 'support'):
            self.assertIn(result['review'][dim]['status'], {'valid', 'invalid', 'supported', 'insufficient', 'not_applicable'})
            self.assertIsInstance(result['review'][dim]['issues'], list)
        self.assertEqual(result['review']['existence']['status'], 'valid')
        self.assertEqual(result['review']['support']['status'], 'supported')

    def test_selected_five_does_not_call_the_single_diagnosis_gate(self):
        with patch('evidence_review.audited_candidate', side_effect=AssertionError('legacy gate was called')):
            result = adapter.analyze_reviewed(fixture(), engine='five_dimensions')
        self.assertEqual(len(result['observations']), 1)

    def test_invalid_proposal_cannot_survive_as_result_observation(self):
        request = fixture();raw = adapter.analyze(request)
        raw['observations'][0]['evidenceRefs'].append({'nodeId': 'invented', 'field': 'error', 'quote': 'failure'})
        before = copy.deepcopy(raw)
        with patch.object(adapter, 'analyze', return_value=raw):
            result = adapter.analyze_reviewed(request, engine='five_dimensions')
        self.assertEqual(result['observations'], [])
        self.assertIsNone(result['diagnosis']['moduleId'])
        self.assertEqual(result['audit']['reviews'][0]['existence'], 'invalid')
        self.assertEqual(result['audit']['reviews'][0]['observations'], [])
        self.assertEqual(result['audit']['reviews'][0]['candidate'], before['observations'][0])
        self.assertNotIn('invented', {r['nodeId'] for r in result['diagnosis']['evidenceRefs']})

    def test_one_bad_proposal_does_not_discard_another_valid_observation(self):
        request = fixture();raw = adapter.analyze(request)
        good = copy.deepcopy(raw['observations'][0])
        bad = copy.deepcopy(good)
        bad['evidenceRefs'][0]['quote'] = 'this quote is not in the source'
        raw['observations'] = [bad, good]
        with patch.object(adapter, 'analyze', return_value=raw):
            result = adapter.analyze_reviewed(request, engine='five_dimensions')
        self.assertEqual(len(result['observations']), 1)
        self.assertEqual(len(result['audit']['reviews']), 2)
        self.assertEqual(result['audit']['reviews'][0]['decision'], 'needs_review')
        self.assertEqual(result['audit']['reviews'][1]['decision'], 'supported')

    def test_multiple_partial_trace_failures_are_independently_retained(self):
        request = fixture()
        extra = copy.deepcopy(request['nodes'])
        for i, n in enumerate(extra):
            n.update(id='second-' + n['id'], messageId='second-' + n['messageId'],
                     sourcePointer='messages.second-' + n['id'], toolCallId='tc2',
                     toolName='billing.lookup', sequence=i + 2)
        request['nodes'].extend(extra)
        result = adapter.analyze_reviewed(request, engine='five_dimensions')
        self.assertFalse(request['coverage']['complete'])
        self.assertEqual({o['nodeId'] for o in result['observations']}, {'result', 'second-result'})
        self.assertEqual(len(result['audit']['reviews']), 2)
        self.assertTrue(all(r['decision']=='supported' for r in result['audit']['reviews']))
        self.assertTrue(all(r['causalSupport']=='insufficient' for r in result['audit']['reviews']))

    def test_root_proposal_is_audited_but_never_promoted_or_blocking(self):
        request = fixture();raw = adapter.analyze(request)
        root = {**copy.deepcopy(raw['observations'][0]), 'claimLevel': 'root_cause', 'moduleId': 'L2.2'}
        raw['observations'].insert(0, root)
        with patch.object(adapter, 'analyze', return_value=raw):
            result = adapter.analyze_reviewed(request, engine='five_dimensions')
        self.assertEqual(len(result['observations']), 1)
        self.assertIsNone(result['diagnosis']['moduleId'])
        self.assertEqual(result['audit']['reviews'][0]['candidate'], root)
        self.assertEqual(result['audit']['reviews'][0]['observations'], [])
        self.assertEqual(result['audit']['reviews'][0]['causalSupport'], 'insufficient')

    def test_explicit_rollback_keeps_original_legacy_observations_and_gate(self):
        request = fixture();before = copy.deepcopy(request)
        raw = adapter.analyze(request)
        selected = adapter.analyze_reviewed(request, engine='five_dimensions')
        legacy = adapter.analyze_reviewed(request, engine='legacy')
        self.assertEqual(request, before)
        self.assertEqual(legacy['observations'], raw['observations'])
        self.assertEqual(legacy['observations'][0]['category'], 'external_transport')
        self.assertEqual(legacy['review']['support']['status'], 'insufficient')
        self.assertEqual(selected['review']['support']['status'], 'supported')
        self.assertEqual(selected['observations'][0]['category'], 'observed_execution_failure')
        self.assertIsNone(legacy['diagnosis']['moduleId'])

    def test_completed_empty_source_remains_unknown_without_claims(self):
        request = fixture();request['nodes'] = []
        result = adapter.analyze_reviewed(request, engine='five_dimensions')
        self.assertEqual(result['jobExecution']['status'], 'completed')
        self.assertEqual(result['diagnosis']['status'], 'unknown')
        self.assertEqual(result['observations'], [])
        self.assertEqual(result['audit']['reviews'], [])
        self.assertEqual(result['review']['existence']['status'], 'not_applicable')

    def cli(self, engine=None):
        # Child processes inherit no model/provider keys. No network or services.
        env = {k: os.environ[k] for k in ('PATH', 'SystemRoot', 'WINDIR', 'TEMP', 'TMP') if k in os.environ}
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        if engine is not None:env['EVAL_ATTRIBUTION_REVIEW_ENGINE'] = engine
        p = subprocess.run([sys.executable, '-B', 'adapter.py'], cwd=HERE, env=env,
                           input=json.dumps(fixture()), encoding='utf-8',
                           capture_output=True, timeout=10, check=False)
        return p, json.loads(p.stdout)

    def test_cli_defaults_to_legacy_due_to_quality_promotion_gate(self):
        p, result = self.cli()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(result['observations'][0]['category'], 'external_transport')
        self.assertEqual(result['review']['support']['status'], 'insufficient')
        self.assertNotEqual(result.get('audit', {}).get('engine'), 'five_dimensions')

    def test_cli_can_explicitly_select_five_dimensions(self):
        p, result = self.cli('five_dimensions')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(result['audit']['engine'], 'five_dimensions')
        self.assertEqual(result['observations'][0]['category'], 'observed_execution_failure')

    def test_python_defaults_to_unchanged_legacy(self):
        request = fixture()
        self.assertEqual(adapter.analyze_reviewed(request), adapter.analyze_reviewed(request, engine='legacy'))

    def test_cli_explicit_legacy_switch_restores_old_gate(self):
        p, result = self.cli('legacy')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(result['observations'][0]['category'], 'external_transport')
        self.assertEqual(result['review']['support']['status'], 'insufficient')

    def test_unknown_engine_fails_closed(self):
        with self.assertRaises((adapter.ContractError, ValueError)):
            adapter.analyze_reviewed(fixture(), engine='unknown-reviewer')
        p, result = self.cli('unknown-reviewer')
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(result['jobExecution']['status'], 'failed')
        self.assertEqual(result['observations'], [])


if __name__ == '__main__':unittest.main()
