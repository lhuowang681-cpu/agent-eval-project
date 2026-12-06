import unittest,copy,json,collections
from common import *
from build_dataset import clean_trajectory,revisions,oracle,FAMILY
from evaluate_deterministic import assess,normalize
class DatasetRegressionTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.cases=rows(D/'data/canonical.jsonl');cls.views=rows(D/'data/source_views.jsonl');cls.by={(v['source']['source_set'],v['source']['source_id']):v for v in cls.views}
 def test_lineage_conservation(self):
  m=read(D/'lineage/LINEAGE_MAP.json');self.assertEqual(m['source_rows'],180);self.assertEqual(m['raw_unique_content'],171);self.assertEqual(len(m['records']),180);self.assertEqual(len(self.views),180)
 def test_cleaned_unique_and_split(self):
  self.assertEqual(len({digest(content(r['trajectory'])) for r in self.cases}),len(self.cases))
  a={r['template_family_id'] for r in self.cases if r['split']=='dev'};b={r['template_family_id'] for r in self.cases if r['split']=='test'};self.assertFalse(a&b)
 def test_all_gold_citations_exist(self):
  for r in self.cases:
   for o in r['observation_labels']:self.assertTrue(not o['evidenceRefs'] or valid_refs(r['trajectory'],o['evidenceRefs']))
 def test_adjudication_add_and_exclude(self):
  self.assertEqual(len(self.by['acceptance40','fresh-28']['observation_labels']),2)
  self.assertEqual([o['category'] for o in self.by['acceptance40','fresh-37']['observation_labels']],['execution_failure'])
 def test_root_unknown_does_not_erase_added_observation(self):
  for cid in ('case-32','case-36'):
   obs=self.by['semantic-round2',cid]['observation_labels'];self.assertTrue(any(o['truth']=='correct' and o['category']=='answer_tool_mismatch' for o in obs));self.assertFalse(any(o['claimLevel']=='root_cause' for o in obs))
 def test_eight_label_revisions_retained(self):
  for cid in ('case-10','case-11','case-15','case-16','case-17','case-19','case-20','case-48'):
   v=self.by['semantic-round2',cid];self.assertTrue(v['source']['label_revisions']);self.assertTrue(v['observation_labels'][0]['human_supportable'])
 def test_wrong_candidate_scope_stays_wrong(self):
  candidates=[c for r in self.cases for c in r['candidate_reviews'] if c['source']['source_id'] in ('holdout8','holdout21','dev8')]
  self.assertEqual(len(candidates),3)
  for c in candidates:self.assertEqual(c['expected']['source_scope'],'mismatched');self.assertNotEqual(c['candidate']['scope'],c['input_trajectory']['scope'])
 def test_fake_candidate_does_not_delete_true_observation(self):
  for sid in ('holdout7','holdout20'):
   v=self.by['semantic-v1-holdout',sid];self.assertTrue(v['observation_labels'][0]['truth']=='correct');self.assertTrue(valid_refs(v['trajectory'],v['observation_labels'][0]['evidenceRefs']))
 def test_partial_scope_views_not_erased_by_content_merge(self):
  a=self.by['system-review','0'];b=self.by['system-review','5'];self.assertEqual(a['canonical_trajectory_id'],b['canonical_trajectory_id']);self.assertTrue(scope_ok(a['trajectory']));self.assertFalse(scope_ok(b['trajectory']))
 def test_dangling_parent_not_silently_fixed(self):
  v=self.by['acceptance40','fresh-18'];ids={n['id'] for n in v['trajectory']['nodes']};self.assertTrue(any(n.get('parentId') and n['parentId'] not in ids for n in v['trajectory']['nodes']))
 def test_round2_diagnostic_prompts_removed(self):
  for sid in ('case-22','case-34','case-35'):
   t=self.by['semantic-round2',sid]['trajectory'];s=canon([n['content'] for n in t['nodes'] if n['role']=='user']);self.assertNotIn('最终答案正确',s);self.assertNotIn('根因',s);self.assertNotIn('最终答对',s)
 def test_unrelated_failure_not_recovered(self):
  v=self.by['semantic-round2','case-34'];cid=v['canonical_trajectory_id'];c=next(r for r in self.cases if r['canonical_trajectory_id']==cid)
  for o in c['observation_labels']:
   if o['category']=='execution_failure':self.assertIsNot(o['recovered'],True)
 def test_root_claim_cannot_borrow_observation_truth(self):
  case=next(r for r in self.cases if any(o['truth']=='correct' and o['category']=='answer_tool_mismatch' for o in r['observation_labels']));g=next(o for o in case['observation_labels'] if o['truth']=='correct' and o['category']=='answer_tool_mismatch');pred=copy.deepcopy(g);pred['claimLevel']='root_cause';self.assertNotEqual(assess(case,[pred])['claims'][0]['truth'],'correct')
 def test_no_fake_human_signatures(self):
  log=read(D/'review/human_review_log.json')
  for r in log['entries']:self.assertEqual(r['status'],'pending');self.assertIsNone(r['signed_by']);self.assertIsNone(r['signed_at'])
 def test_offline_guard(self):
  import socket
  with self.assertRaises(RuntimeError):socket.create_connection(('127.0.0.1',80))
 def test_zero_predictions_precision_is_na(self):
  from evaluate_deterministic import summary
  c=self.cases[0];record={'assessment':{'rules':assess(c,[])},'latency_ms':{'rules':0}}
  self.assertIsNone(summary([c],[record],'rules')['observation_precision'])
 def test_execution_error_not_counted_abstention(self):
  from evaluate_deterministic import summary
  c=self.cases[0];r={'assessment':{'rules':assess(c,[])},'latency_ms':{'rules':0},'errors':{'rules':'ValueError'}}
  s=summary([c],[r],'rules');self.assertEqual(s['execution_errors'],1);self.assertEqual(s['abstentions'],0)
 def test_parameter_fault_has_call_location(self):
  for c in self.cases:
   for o in c['observation_labels']:
    if o['category']=='parameter_task_mismatch' and any(n['role']=='call' and n['id'] in {r['nodeId'] for r in o['evidenceRefs']} for n in c['trajectory']['nodes']):self.assertIsNotNone(o['step']);self.assertIsNotNone(o['toolCallId'])
 def test_fpr_upper_uses_union(self):
  from evaluate_deterministic import summary
  c=copy.deepcopy(self.cases[0]);c['quadrant']='C_normal_or_recovered'
  a={'claims':[{'truth':'incorrect','signature':'x','independent_support':False},{'truth':'unknown','signature':'y','independent_support':False}],'positive_signatures':[],'supported_signatures':[]}
  r={'assessment':{'rules':a},'latency_ms':{'rules':0}}
  s=summary([c],[r],'rules');self.assertEqual(s['normal_recovered_conservative_fpr_upper'],1);self.assertEqual(s['wrong_and_unknown_case_overlap'],1)
if __name__=='__main__':unittest.main(verbosity=2)
