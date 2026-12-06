"""Local rule and evidence assessment against legacy oracle, never new model output."""
from common import *
import time,collections,csv,statistics
def normalize(o,t):
 o=copy.deepcopy(o)
 if o.get('category') not in ('parameter_task_mismatch','answer_tool_mismatch','stale_information_use'):
  toolids={n['id'] for n in t['nodes'] if n['role'] in ('tool','error')};o['nodeId']=o.get('nodeId') or next((r['nodeId'] for r in o.get('evidenceRefs',[]) if r['nodeId'] in toolids),None)
  # Identical duplicate payloads for one tool call are one event witness.
  n=next((n for n in t['nodes'] if n['id']==o['nodeId']),None)
  if n:
   same=[x for x in t['nodes'] if x['role']==n['role'] and x.get('toolCallId')==n.get('toolCallId') and x.get('toolName')==n.get('toolName') and x.get('toolSource')==n.get('toolSource') and x.get('content')==n.get('content') and x.get('error')==n.get('error')]
   o['nodeId']=min(same,key=lambda n:n['sequence'])['id']
 return o
def assess(case,preds):
 t=case['trajectory'];gold=case['observation_labels'];groups=collections.defaultdict(list)
 for g in gold:groups[sig(normalize(g,t))].append(g)
 positive={k for k,gs in groups.items() if any(g['truth']=='correct' for g in gs)}
 claims=[];matched=set();adequate=set()
 for o in preds:
  o=normalize(o,t);key=sig(o);gs=groups.get(key,[]);truth='correct' if any(g['truth']=='correct' for g in gs) else 'incorrect' if gs and all(g['truth']=='incorrect' for g in gs) else 'unknown'
  valid=valid_refs(t,o.get('evidenceRefs',[]));pairs={(r['nodeId'],r['field']) for r in o.get('evidenceRefs',[])}
  # Compare support to independent cited gold requirements, not reviewer decisions.
  support=truth=='correct' and valid and scope_ok(t) and any(g['truth']=='correct' and g['human_supportable'] is True and {(r['nodeId'],r['field']) for r in g['evidenceRefs']}<=pairs for g in gs)
  if truth=='correct':matched.add(key)
  if support:adequate.add(key)
  reasons=[]
  if truth!='correct':reasons.append('known_wrong' if truth=='incorrect' else 'unjudged_truth')
  if not valid:reasons.append('invalid_citations')
  if not scope_ok(t):reasons.append('scope_mismatch')
  if truth=='correct' and not support and valid and scope_ok(t):reasons.append('missing_required_gold_fields_or_human_support')
  claims.append({'signature':key,'truth':truth,'independent_support':support,'support_failure_reasons':reasons,'valid_references':valid,'prediction':o})
 return {'claims':claims,'positive_signatures':sorted(positive),'matched_signatures':sorted(matched),'supported_signatures':sorted(adequate),'abstain':not preds}
def summary(cases,records,method):
 claims=correct=incorrect=unknown=targets=matched=covered=abstain=normal=normalbad=normalunknown=case_predictions=case_correct=positive_cases=0
 support_fail=gap=normalunion=normaloverlap=execution_errors=0;times=[];support_reasons=collections.Counter()
 for case,r in zip(cases,records):
  a=r['assessment'][method];pred=a['claims'];good={v['signature'] for v in pred if v['truth']=='correct'};adequate=set(a['supported_signatures']);pos=set(a['positive_signatures'])
  failed=method in r.get('errors',{});execution_errors+=failed
  targets+=len(pos);matched+=len(good&pos);positive_cases+=bool(pos);covered+=bool(good&pos);abstain+=not pred and not failed;case_predictions+=bool(pred)
  case_correct+=bool(pred) and bool(pos) and pos<=good and all(v['truth']=='correct' for v in pred)
  for v in pred:
   claims+=1;correct+=v['truth']=='correct';incorrect+=v['truth']=='incorrect';unknown+=v['truth']=='unknown';support_fail+=not v['independent_support'];support_reasons.update(v.get('support_failure_reasons',[]))
  if method=='reviewed':gap+=len(set(r['assessment']['enhanced']['supported_signatures'])-adequate)
  if case['quadrant'] in ('B_confounder_interference','C_normal_or_recovered'):
   bad=any(v['truth']=='incorrect' for v in pred);unjudged=any(v['truth']=='unknown' for v in pred)
   normal+=1;normalbad+=bad;normalunknown+=unjudged;normalunion+=bad or unjudged;normaloverlap+=bad and unjudged
  times.append(r['latency_ms'][method])
 ratio=lambda n,d:n/d if d else None
 return {'cases':len(cases),'claims':claims,'correct':correct,'incorrect':incorrect,'unjudged':unknown,'observation_precision':ratio(correct,claims),'precision_interval':[ratio(correct,claims),ratio(correct+unknown,claims)],'judged_precision':ratio(correct,correct+incorrect),'gold_observations':targets,'matched_observations':matched,'observation_recall':ratio(matched,targets),'positive_cases':positive_cases,'covered_cases':covered,'case_recall':ratio(covered,positive_cases),'case_prediction_count':case_predictions,'fully_correct_positive_cases':case_correct,'case_precision':ratio(case_correct,case_predictions),'abstentions':abstain,'execution_errors':execution_errors,'abstention_rate':ratio(abstain,len(cases)),'false_support_or_unproven':support_fail if method=='reviewed' else None,'support_failure_reasons_nonexclusive':dict(support_reasons) if method=='reviewed' else None,'false_gap':gap if method=='reviewed' else None,'normal_recovered_cases':normal,'known_false_positive_cases':normalbad,'unjudged_prediction_cases':normalunknown,'wrong_and_unknown_case_overlap':normaloverlap,'normal_recovered_known_fpr':ratio(normalbad,normal),'normal_recovered_conservative_fpr_upper':ratio(normalunion,normal),'mean_local_ms':statistics.mean(times) if times else None,'root_accuracy':None,'tokens':0,'api_cost':0,'limitations':'unmatched predictions are UNKNOWN, not automatically incorrect; precision is conservative lower bound with unknown without credit; case precision requires complete positive target coverage with no unjudged claims. Support errors include unproven, not necessarily false facts; execution errors are not abstentions.'}
def main():
 adapter,generate,semreview,explicit_review,group=algorithms();cases=rows(D/'data/canonical.jsonl');records=[];candidate_records=[]
 from evidence_review import review_candidate as old_review
 for case in cases:
  t=copy.deepcopy(case['trajectory']);before=canon(t);errors={};lat={};out={}
  start=time.perf_counter()
  try:out['rules']=adapter.analyze(t)['observations']
  except Exception as ex:out['rules']=[];errors['rules']=type(ex).__name__
  lat['rules']=(time.perf_counter()-start)*1000
  start=time.perf_counter()
  try:candidate=generate(t);out['enhanced']=out['rules']+candidate['observations']
  except Exception as ex:candidate=None;out['enhanced']=out['rules'];errors['enhanced']=type(ex).__name__
  lat['enhanced']=(time.perf_counter()-start)*1000+lat['rules']
  start=time.perf_counter();reviews=[];reviewed=[]
  for ob in out['rules']:
   gate=explicit_review(t,ob['evidenceRefs'],ob.get('claimLevel','observation'));reviews.append(gate);reviewed+=gate['observations'] if gate['decision']=='supported' else []
  semantic_gate=semreview(t,candidate) if candidate else None
  if semantic_gate:reviewed+=semantic_gate['supportedObservations']
  # Same bounded proposition is counted once per method/trajectory.
  for name,preds in list(out.items())+[('reviewed',reviewed)]:
   unique={}
   for p in preds:unique.setdefault(sig(normalize(p,t)),p)
   out[name]=list(unique.values())
  lat['reviewed']=(time.perf_counter()-start)*1000+lat['enhanced']
  assert canon(t)==before
  records.append({'canonical_trajectory_id':case['canonical_trajectory_id'],'split':case['split'],'quadrant':case['quadrant'],'outputs':out,'assessment':{k:assess(case,v) for k,v in out.items()},'latency_ms':lat,'errors':errors,'explicit_reviews':reviews,'semantic_review':semantic_gate})
  for cv in case['candidate_reviews']:
   v=cv['candidate'];vt=cv.get('input_trajectory',t);refs=v.get('evidenceRefs',[]) if cv['engine']!='semantic' else [r for ob in v['observations'] for r in ob['evidenceRefs']];claim=v.get('claimLevel','observation')
   start=time.perf_counter();gate=explicit_review(vt,refs,claim);elapsed=(time.perf_counter()-start)*1000
   source='matched' if scope_ok(vt) and (cv['engine']!='semantic' or (v.get('scope')==vt['scope'] and v.get('inputDigest')==vt['inputDigest'])) else 'mismatched'
   # Source identity mismatch is a caller contract boundary. Do not repair a candidate.
   actual={'existence':gate['existence'] if refs else 'not_applicable','source_scope':'mismatched' if 'scope_mismatch' in gate['issues'] else 'unknown' if gate['source']=='insufficient' else 'matched','local_support':gate['localSupport'],'causal_support':gate['causalSupport'],'global_coverage':'complete' if gate['global']['complete'] else 'partial'}
   old=None
   native_start=time.perf_counter()
   if cv['engine']=='legacy':
    try:old=old_review(vt,v)
    except Exception as ex:old={'execution_error':type(ex).__name__}
   sr=semreview(vt,v) if cv['engine']=='semantic' else None
   native_ms=(time.perf_counter()-native_start)*1000 if cv['engine']!='explicit' else elapsed
   candidate_records.append({'canonical_trajectory_id':case['canonical_trajectory_id'],'candidate_id':cv['candidate_id'],'engine':cv['engine'],'split':case['split'],'expected':cv['expected'],'expected_overall_supported':cv['expected_overall_supported'],'actual':actual,'explicit_review':gate,'semantic_review':sr,'old_review':old,'caller_identity_matches':source=='matched','explicit_review_alone_does_not_validate_candidate_identity':cv['engine']=='semantic','local_ms':elapsed,'native_gate_local_ms':native_ms})
 jsonl('evaluation/PER_CASE_RESULTS.jsonl',records);jsonl('evaluation/CANDIDATE_FIVE_DIMENSION_RESULTS.jsonl',candidate_records)
 summaries={}
 slices={'all':list(range(len(cases))),'dev':[i for i,c in enumerate(cases) if c['split']=='dev'],'test':[i for i,c in enumerate(cases) if c['split']=='test']}
 slices.update({q:[i for i,c in enumerate(cases) if c['quadrant']==q] for q in sorted({c['quadrant'] for c in cases})})
 for name,inds in slices.items():summaries[name]={m:summary([cases[i] for i in inds],[records[i] for i in inds],m) for m in ('rules','enhanced','reviewed')}
 cvsummary={}
 for engine in ('all','explicit','legacy','semantic'):
  rr=[r for r in candidate_records if engine=='all' or r['engine']==engine];dims={}
  for dim in ['existence','source_scope','local_support','causal_support','global_coverage']:
   known=[r for r in rr if r['expected'][dim]!='unknown'];dims[dim]={'judged':len(known),'matching':sum(r['expected'][dim]==r['actual'][dim] for r in known),'accuracy':sum(r['expected'][dim]==r['actual'][dim] for r in known)/len(known) if known else None}
  comparable=engine=='explicit'
  native=[r for r in rr if r['engine']==engine] if engine!='all' else []
  def native_accept(r):
   if engine=='semantic':return bool((r['semantic_review'] or {}).get('supportedObservations'))
   if engine=='legacy':return (r['old_review'] or {}).get('support',{}).get('status')=='supported'
   return r['explicit_review']['decision']=='supported'
  cvsummary[engine]={'views':len(rr),'dimensions':dims,'accepted':sum(r['explicit_review']['decision']=='supported' for r in rr),'explicit_contract_comparable':comparable,'false_support':sum(r['explicit_review']['decision']=='supported' and r['expected_overall_supported'] is not True for r in rr) if comparable else None,'false_gap':sum(r['expected_overall_supported'] is True and r['explicit_review']['decision']!='supported' for r in rr) if comparable else None,'cross_contract_raw_policy_mismatches_NOT_false_support':sum(r['explicit_review']['decision']=='supported' and r['expected_overall_supported'] is not True for r in rr) if not comparable else None,'native_gate':{'mean_local_ms':statistics.mean(r['native_gate_local_ms'] for r in native) if native else None,'judged':sum(r['expected_overall_supported'] is not None for r in native),'accepted':sum(native_accept(r) for r in native),'false_support':sum(native_accept(r) and r['expected_overall_supported'] is False for r in native),'false_gap':sum(r['expected_overall_supported'] is True and not native_accept(r) for r in native)},'scope_mismatch_not_rejected_by_explicit_api':sum(not r['caller_identity_matches'] and r['explicit_review']['decision']=='supported' for r in rr),'mean_local_ms':statistics.mean(r['local_ms'] for r in rr) if rr else None,'scope':'Full five-dimensional acceptance measured on 12 native explicit contracts; cross-contract dimensions are compatibility diagnostics. Standalone explicit review accepts only a bounded execution observation, not original arbitrary category/summary.'}
 write('evaluation/BASELINE_SUMMARY.json',{'mode':'deterministic_offline_NOT_LLM','inference_calls':0,'network_requests':0,'slices':summaries,'candidate_five_dimension':cvsummary,'metrics_definition':{'observation_precision':'correct/all emitted bounded claims, no credit for unknown; zero predictions=null/NA','observation_recall':'distinct correct signatures hit / legacy true signatures','case_precision':'fully correct positive cases / cases emitting claims; abstention never counted correct','false_support_or_unproven':'accepted claims lacking adequate independent gold citation support; separate wrong/unjudged retained','false_gap':'raw enhanced supported gold signatures not retained','normal_fpr':'known wrong output cases / B,C cases; unknown upper bound separately','five_dimension':'explicit_review standalone on authored candidates; semantic verifier outcomes stored separately; not proof it supports semantic comparisons','root_accuracy':'NA: no confirmed causal roots'}})
 p=D/'evaluation/baseline_metrics.csv'
 with p.open('w',encoding='utf-8-sig',newline='') as f:
  rr=[{'slice':s,'method':m,**v} for s,methods in summaries.items() for m,v in methods.items()];w=csv.DictWriter(f,fieldnames=rr[0]);w.writeheader();w.writerows(rr)
 print(canon({'cases':len(cases),'candidate_views':len(candidate_records),'all':summaries['all'],'candidate_five_dimensional':cvsummary}))
if __name__=='__main__':main()
