"""Engineering acceptance of enhanced deterministic candidates and one ledger."""
import ast
import copy
import hashlib
from pathlib import Path
import unittest

import adapter
import comparison_rules
from failure_analysis import build_report
from test_semantic_review import fixture


class UnifiedPipelineTests(unittest.TestCase):
    def test_three_kinds_share_diagnostic_and_downstream_event_contract(self):
        t = fixture()
        # Introduce a trustworthy older result matching the wrong answer.
        old_call = copy.deepcopy(t['nodes'][1])
        old_call.update(id='old-call', toolCallId='old', arguments='{"orderId":"A1","year":2025}')
        old_result = copy.deepcopy(t['nodes'][2])
        old_result.update(id='old-result', toolCallId='old', content='{"success":true,"data":{"orderId":"A1","status":"shipped"}}')
        t['nodes'][1:1] = [old_call, old_result]
        for i, n in enumerate(t['nodes']):n['sequence'] = i
        before = copy.deepcopy(t)
        d = adapter.analyze_reviewed(t, engine='five_dimensions')
        self.assertEqual(t, before)
        self.assertEqual({o['category'] for o in d['observations']}, {
            'parameter_task_mismatch', 'answer_tool_mismatch', 'stale_information_use'})
        self.assertTrue(all(r['decision'] == 'supported' for r in d['audit']['reviews']))
        self.assertTrue(all(o['moduleId'] is None for o in d['observations']))
        r = build_report([{'trajectory':t,'diagnostic':d,'jobId':'job'}], 'test')
        self.assertEqual(r['summary']['uniqueEvents'], 3)
        self.assertEqual(r['summary']['patterns'], 3)
        self.assertEqual(r['skipped'], [])

    def test_supported_flag_cannot_make_a_wrong_comparison_into_an_event(self):
        t = fixture();d = adapter.analyze_reviewed(t, engine='five_dimensions')
        self.assertEqual(len(d['observations']), 2)
        for o in d['observations']:o['comparison']['expected'] = 'forged'
        for r in d['audit']['reviews']:
            for o in r['observations']:o['comparison']['expected'] = 'forged'
        r = build_report([{'trajectory':t,'diagnostic':d}])
        self.assertEqual(r['summary']['uniqueEvents'], 0)
        self.assertTrue(all(s['code'] == 'invalid_or_unproven_comparison' for s in r['skipped']))

    def test_normal_correct_response_produces_no_comparison(self):
        t = fixture();t['nodes'][1]['arguments']='{"orderId":"A1","year":2025}'
        t['nodes'][-1]['content']='{"orderId":"A1","status":"pending"}'
        d = adapter.analyze_reviewed(t, engine='five_dimensions')
        self.assertEqual(d['observations'], [])
        self.assertEqual(d['diagnosis']['status'], 'unknown')

    def test_different_json_entity_types_do_not_generate_a_comparison(self):
        t = fixture();t['nodes'][1]['arguments']='{"orderId":1,"year":2025}'
        t['nodes'][2]['content']='{"success":true,"data":{"orderId":true,"status":"pending"}}'
        t['nodes'][-1]['content']='{"orderId":1,"status":"shipped"}'
        self.assertEqual(comparison_rules.generate(t)['observations'], [])
        self.assertEqual(adapter.analyze_reviewed(t)['observations'], [])

    def test_legacy_rollback_keeps_exact_old_candidate_behavior(self):
        t = fixture()
        self.assertEqual(adapter.analyze_reviewed(t, engine='legacy')['observations'], [])
        self.assertEqual(len(adapter.analyze_reviewed(t, engine='five_dimensions')['observations']), 2)

    def test_comparison_generator_preserves_source_with_declared_identity_fix(self):
        path = Path(__file__).resolve().parents[3] / comparison_rules.SOURCE_PATH
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), comparison_rules.SOURCE_SHA256)
        expected = path.read_text(encoding='utf-8').replace(
            "data['orderId']==final.get('orderId')", "equal(data['orderId'],final.get('orderId'))").replace(
            "index[n['id']]['data'].get('orderId')==final.get('orderId')",
            "equal(index[n['id']]['data'].get('orderId'),final.get('orderId'))")
        old = ast.parse(expected)
        new = ast.parse(Path(comparison_rules.__file__).read_text(encoding='utf-8'))
        for name in ('envelope','generate'):
            a = next(n for n in old.body if isinstance(n,ast.FunctionDef) and n.name==name)
            b = next(n for n in new.body if isinstance(n,ast.FunctionDef) and n.name==name)
            self.assertEqual(ast.dump(a,include_attributes=False),ast.dump(b,include_attributes=False))


if __name__ == '__main__':unittest.main()
