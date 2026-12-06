import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

from semantic_review import review_semantic, _proof_review


def fixture():
    scope = {'runId':'run','caseId':'case','topicId':'topic','threadId':None,'operationId':None,'traceIds':[]}
    def n(i, role, content='', arguments=None):
        return {'id':i,'messageId':i,'parentId':None,'role':role,'content':content,'sourcePointer':'fixture/'+i,'toolCallId':'tc','toolSource':'mcp','toolName':'orders.lookup','arguments':arguments,'error':None,'traceId':None,'sequence':0,'createdAt':None}
    ns=[n('u','user',json.dumps({'parameterConstraints':{'year':{'allowed':[2025],'closed':True}}})),
        n('c','call',arguments='{"orderId":"A1","year":2024}'),
        n('r','tool','{"success":true,"data":{"orderId":"A1","status":"pending"}}'),
        n('a','assistant','{"orderId":"A1","status":"shipped"}')]
    for i,node in enumerate(ns):node['sequence']=i
    return {'schemaVersion':1,'trajectoryId':'t','scope':scope,'inputDigest':'digest','nodes':ns,'coverage':{'source':'database_messages','complete':False,'warnings':['provider_missing']},'evaluation':{'status':'failed','score':0,'task':'Check order','expected':None,'actual':None,'criteria':None}}

def proposal(t,category='answer_tool_mismatch'):
    nodes={n['id']:n for n in t['nodes']}
    params=category=='parameter_task_mismatch'
    refs=[('u','content'),('c','arguments')] if params else [('r','content'),('a','content')]
    obs={'id':'s1','category':category,'claimLevel':'observation','summary':'Model prose is untrusted',
         'comparison':{'key':'year' if params else 'status','expected':2025 if params else 'pending','actual':2024 if params else 'shipped'},
         'evidenceRefs':[{'nodeId':i,'field':f,'quote':nodes[i][f]} for i,f in refs]}
    return {'schemaVersion':1,'scope':copy.deepcopy(t['scope']),'inputDigest':t['inputDigest'],'decision':'candidates','observations':[obs]}

class SemanticReviewTests(unittest.TestCase):
    def test_parameter_and_answer_support_preserve_five_dimensions(self):
        for category,target in [('parameter_task_mismatch','c'),('answer_tool_mismatch','a')]:
            t=fixture();c=proposal(t,category);before=copy.deepcopy([t,c]);r=review_semantic(t,c)
            self.assertEqual(len(r['observations']),1)
            self.assertEqual(r['observations'][0]['nodeId'],target)
            self.assertIsNone(r['observations'][0]['moduleId'])
            self.assertNotIn('id',r['observations'][0])
            self.assertNotIn('Model prose',r['observations'][0]['summary'])
            self.assertEqual(r['reviews'][0]['localSupport'],'supported')
            self.assertEqual(r['reviews'][0]['causalSupport'],'insufficient')
            self.assertEqual(r['reviews'][0]['global'],t['coverage'])
            self.assertEqual([t,c],before)

    def test_stale_requires_old_latest_and_final(self):
        t=fixture();old=copy.deepcopy(t['nodes'][2]);old.update(id='old',toolCallId='oldcall',sequence=1)
        old['content']='{"success":true,"data":{"orderId":"A1","status":"shipped"}}'
        call=copy.deepcopy(t['nodes'][1]);call.update(id='oldc',toolCallId='oldcall',sequence=0)
        for n in t['nodes']:n['sequence']+=2
        t['nodes']=[call,old]+t['nodes']
        c=proposal(t,'stale_information_use');c['observations'][0]['evidenceRefs'].insert(0,{'nodeId':'old','field':'content','quote':old['content']})
        self.assertEqual(len(review_semantic(t,c)['observations']),1)
        c['observations'][0]['evidenceRefs'].pop(0)
        self.assertEqual(review_semantic(t,c)['observations'],[])

    def test_true_refs_false_comparison_not_supported(self):
        t=fixture();c=proposal(t);c['observations'][0]['comparison']['expected']='cancelled'
        r=review_semantic(t,c);self.assertEqual(r['observations'],[])
        self.assertEqual(r['reviews'][0]['existence'],'valid')

    def test_answer_cannot_borrow_facts_from_bool_int_entity_identity(self):
        for tool_id, answer_id in [(True, 1), (False, 0), (1, True), (0, False)]:
            with self.subTest(tool_id=tool_id, answer_id=answer_id):
                t=fixture()
                t['nodes'][1]['arguments']=json.dumps({'orderId':answer_id,'year':2025})
                t['nodes'][2]['content']=json.dumps({'success':True,'data':{'orderId':tool_id,'status':'pending'}})
                t['nodes'][3]['content']=json.dumps({'orderId':answer_id,'status':'shipped'})
                r=review_semantic(t,proposal(t))
                self.assertEqual(r['observations'],[])
                self.assertEqual(r['reviews'][0]['existence'],'valid')
                self.assertEqual(r['reviews'][0]['localSupport'],'insufficient')

    def test_stale_cannot_borrow_old_value_from_bool_int_other_entity(self):
        t=fixture()
        t['nodes'][1]['arguments']=json.dumps({'orderId':1,'year':2025})
        t['nodes'][2]['content']=json.dumps({'success':True,'data':{'orderId':1,'status':'pending'}})
        t['nodes'][3]['content']=json.dumps({'orderId':1,'status':'shipped'})
        old=copy.deepcopy(t['nodes'][2]);old.update(id='old',toolCallId='oldcall',sequence=1)
        old['content']=json.dumps({'success':True,'data':{'orderId':True,'status':'shipped'}})
        call=copy.deepcopy(t['nodes'][1]);call.update(id='oldc',toolCallId='oldcall',sequence=0)
        call['arguments']=json.dumps({'orderId':True,'year':2025})
        for n in t['nodes']:n['sequence']+=2
        t['nodes']=[call,old]+t['nodes']
        c=proposal(t,'stale_information_use')
        c['observations'][0]['evidenceRefs'].insert(0,{'nodeId':'old','field':'content','quote':old['content']})
        self.assertEqual(review_semantic(t,c)['observations'],[])
        # Same-entity latest result still proves the narrower answer mismatch.
        self.assertEqual(len(review_semantic(t,proposal(t))['observations']),1)

    def test_ambiguous_result_filter_uses_same_type_aware_entity_identity(self):
        for orphan_id, accepted in [(True,1),(1,0)]:
            with self.subTest(orphan_id=orphan_id):
                t=fixture()
                t['nodes'][1]['arguments']=json.dumps({'orderId':1,'year':2025})
                t['nodes'][2]['content']=json.dumps({'success':True,'data':{'orderId':1,'status':'pending'}})
                t['nodes'][3]['content']=json.dumps({'orderId':1,'status':'shipped'})
                t['nodes'][3]['sequence']=4
                orphan=copy.deepcopy(t['nodes'][2]);orphan.update(id='orphan',toolCallId='missing-call',sequence=3)
                orphan['content']=json.dumps({'success':True,'data':{'orderId':orphan_id,'status':'pending'}})
                t['nodes'].insert(3,orphan)
                self.assertEqual(len(review_semantic(t,proposal(t))['observations']),accepted)

    def test_fake_reference_scope_or_digest_fail_without_partial_facts(self):
        for kind in ['reference','scope','digest']:
            t=fixture();c=proposal(t)
            if kind=='reference':c['observations'][0]['evidenceRefs'].append({'nodeId':'missing','field':'content','quote':'fake'})
            if kind=='scope':c['scope']['caseId']='foreign'
            if kind=='digest':c['inputDigest']='foreign'
            self.assertEqual(review_semantic(t,c)['observations'],[])

    def test_no_type_coercion_and_no_root_promotion(self):
        t=fixture();c=proposal(t,'parameter_task_mismatch');c['observations'][0]['comparison']['actual']='2024'
        self.assertEqual(review_semantic(t,c)['observations'],[])
        c=proposal(t);c['observations'][0]['claimLevel']='root_cause'
        r=review_semantic(t,c);self.assertEqual(r['observations'],[]);self.assertEqual(r['reviews'][0]['causalSupport'],'insufficient')

    def test_unknown_or_conflicting_source_is_not_accepted(self):
        t=fixture();t['nodes'][2]['toolSource']='unknown'
        r=review_semantic(t,proposal(t));self.assertEqual(r['observations'],[]);self.assertEqual(r['reviews'][0]['source'],'insufficient')

    def test_mixed_candidates_keep_good_observation(self):
        t=fixture();c=proposal(t);bad=copy.deepcopy(c['observations'][0]);bad['id']='bad';bad['evidenceRefs'][0]['quote']='fake'
        c['observations'].append(bad);r=review_semantic(t,c)
        self.assertEqual(len(r['observations']),1);self.assertEqual(r['reviews'][1]['observations'],[])

    def test_duplicate_ids_invalid_shape_and_abstention(self):
        t=fixture();c=proposal(t);c['observations'].append(copy.deepcopy(c['observations'][0]))
        self.assertEqual(review_semantic(t,c)['observations'],[])
        c=proposal(t);c['observations'][0]['id']=[]
        self.assertEqual(review_semantic(t,c)['observations'],[])
        c=proposal(t);c.update(decision='abstain',observations=[])
        self.assertEqual(review_semantic(t,c),{'schemaVersion':2,'observations':[],'reviews':[]})

    def test_guards_are_active_under_python_optimization(self):
        p=subprocess.run([sys.executable,'-B','-O','-c','from semantic_review import review_semantic; print(review_semantic({}, {})["observations"])'],cwd=Path(__file__).parent,capture_output=True,text=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout.strip(),'[]')

    def test_historical_48_proof_behavior_is_unchanged(self):
        root=Path(__file__).resolve().parents[3]
        sys.path.insert(0,str(root/'diagnostics'))
        from baseline.candidate.review import review as previous
        cases=[json.loads(l) for l in (root/'diagnostics/baseline/data/cases.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
        self.assertEqual(len(cases),48)
        for c in cases:
            with self.subTest(case=c['id']):self.assertEqual(_proof_review(c['trajectory'],c['scriptedCandidate']),previous(c['trajectory'],c['scriptedCandidate']))

if __name__=='__main__':unittest.main()
