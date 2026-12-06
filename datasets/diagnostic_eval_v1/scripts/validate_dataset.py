"""Standard-library-only contract/lineage/leakage checks; never runs a model.

Intentional invalid *candidates* are retained as negative examples. Their expected
existence must disclose invalid references; invalid gold references are errors.
"""
import argparse,collections,json,sys
from common import D,ROOT,rows,read,write,digest,content,skeleton,valid_refs,scope_ok,frozen_check,filehash

REQUIRED={'schema_version','dataset_case_id','canonical_trajectory_id','template_family_id','split','split_regime','quadrant','origin','provenance','trajectory','case_labels','observation_labels','candidate_reviews'}
QUADRANTS={'A_active_fault','B_confounder_interference','C_normal_or_recovered','D_incomplete_or_unproven'}
FORBIDDEN={'title','scenario','kind','explicitFailure','gold','labels','labelRationale','candidate','fixtureCandidate','scriptedCandidate'}
CATEGORIES={'context_window_exceeded','provider_payload_invalid','thinking_type_invalid','model_missing','builtin_tool_contract_invalid','builtin_tool_unavailable','builtin_result_parse_failed','builtin_tool_failure_unclassified','external_permission','external_credential','external_quota','external_timeout','external_transport','external_tool_failure','parameter_task_mismatch','answer_tool_mismatch','stale_information_use','execution_failure'}
DIMENSIONS={
 'existence':{'valid','invalid','not_applicable'},
 'source_scope':{'matched','mismatched','unknown'},
 'local_support':{'supported','insufficient','contradicted','not_applicable','unknown'},
 'causal_support':{'proven','insufficient','contradicted','not_applicable'},
 'global_coverage':{'complete','partial','unknown'},
}
def iter_keys(x,path=''):
 if isinstance(x,dict):
  for k,v in x.items():
   yield path+'/'+k,k
   yield from iter_keys(v,path+'/'+k)
 elif isinstance(x,list):
  for i,v in enumerate(x):yield from iter_keys(v,path+'/'+str(i))

def candidate_refs(view):
 value=view.get('candidate',view.get('payload',view))
 if isinstance(value,dict) and 'observations' in value:
  return [r for o in value['observations'] for r in o.get('evidenceRefs',[])]
 if isinstance(value,dict):return value.get('evidenceRefs',value.get('refs',[]))
 return []

def validate(frozen=False):
 errors=[];negative=[];warnings=[]
 def check(ok,message):
  if not ok:errors.append(message)
 files=['data/canonical.jsonl','data/dev.jsonl','data/test.jsonl','data/inputs.jsonl']
 for f in files:check((D/f).is_file(),'missing '+f)
 if errors:
  result={'passed':False,'errors':errors,'reason':'dataset generation must finish before validation'}
  write('validation/VALIDATION_REPORT.json',result);return result
 canonical=rows(D/files[0]);splits={s:rows(D/('data/'+s+'.jsonl')) for s in ['dev','test']};inputs=rows(D/files[3])
 check(bool(canonical),'empty canonical dataset')
 ids=[r.get('canonical_trajectory_id') for r in canonical]
 check(len(set(ids))==len(ids),'duplicate canonical trajectory ids')
 case_ids=[r.get('dataset_case_id') for r in canonical]
 check(len(set(case_ids))==len(case_ids),'duplicate dataset case ids')
 public={r.get('canonical_trajectory_id'):r for r in inputs}
 check(len(public)==len(inputs),'duplicate public input ids')
 check(set(public)==set(ids),'public input/canonical identities differ')
 for r in canonical:
  rid=r.get('canonical_trajectory_id','missing');prefix=str(rid)+': '
  check(REQUIRED<=r.keys(),prefix+'missing fields '+str(sorted(REQUIRED-r.keys())))
  check(r.get('schema_version')==1,prefix+'schema_version')
  for key in ['dataset_case_id','canonical_trajectory_id','template_family_id']:check(isinstance(r.get(key),str) and bool(r[key]),prefix+key)
  check(r.get('split') in splits,prefix+'split')
  check(r.get('split_regime')=='retrospective_family_isolated',prefix+'split regime')
  check(r.get('quadrant') in QUADRANTS,prefix+'quadrant')
  check(r.get('origin') in {'legacy_controlled_synthetic','deterministic_missing_evidence_projection'},prefix+'origin')
  check(isinstance(r.get('provenance'),dict),prefix+'provenance')
  t=r.get('trajectory',{});ns=t.get('nodes',[])
  check(isinstance(ns,list),prefix+'nodes type')
  check(isinstance(t.get('scope'),dict),prefix+'scope')
  check(isinstance(t.get('inputDigest'),str) and bool(t.get('inputDigest')),prefix+'inputDigest')
  declared=set(r.get('contract_violations_expected',[]))
  actual=[]
  node_ids=[n.get('id') for n in ns]
  if len(set(node_ids))!=len(node_ids):actual.append('duplicate_node_identity')
  seq=[n.get('sequence') for n in ns]
  if len(set(seq))!=len(seq):actual.append('duplicate_sequence')
  if not scope_ok(t):actual.append('cross_scope_nodes')
  if any(n.get('parentId') is not None and n['parentId'] not in set(node_ids) for n in ns):actual.append('dangling_parent')
  for code in actual:
   check(code in declared,prefix+'undeclared trace defect '+code)
  if actual:negative.append({'id':rid,'declared':sorted(declared),'observed':actual,'note':'retained intentional invalid trace; not TS ingestion validation success'})
  labels=r.get('case_labels',{})
  check(labels.get('task_terminal') in {'success','failed','partial','unknown'},prefix+'task terminal enum')
  check(labels.get('has_unrecovered_fault') is None or type(labels.get('has_unrecovered_fault')) is bool,prefix+'has_unrecovered_fault enum')
  check(labels.get('trajectory_completeness') in {'complete','partial','unknown'},prefix+'completeness enum')
  check((labels.get('trajectory_completeness')=='complete')==bool(t.get('coverage',{}).get('complete')),prefix+'coverage/label completeness disagreement')
  check(isinstance(labels.get('missing_evidence'),list),prefix+'missing_evidence list')
  pointermap=r.get('provenance',{}).get('source_pointer_map',[])
  rawpointers=set()
  for source in r.get('provenance',{}).get('sources',[]):
   rawpath=ROOT/source.get('file','')
   check(rawpath.is_file(),prefix+'source file missing')
   if rawpath.is_file():
    check(filehash(rawpath)==source.get('source_sha256'),prefix+'source hash mismatch')
    rawrows=rows(rawpath) if rawpath.suffix=='.jsonl' else read(rawpath)
    original=next((rr for rr in rawrows if str(rr.get('id'))==str(source.get('source_id'))),None) if isinstance(rawrows,list) else None
    check(original is not None,prefix+'source_id missing')
    if original:rawpointers.update(n.get('sourcePointer') for n in original.get('trajectory',{}).get('nodes',[]))
  for i,n in enumerate(ns):
   pointer=n.get('sourcePointer')
   check(isinstance(pointer,str) and bool(pointer),prefix+'empty sourcePointer')
   matches=[x for x in pointermap if x.get('nodeId')==n.get('id') and x.get('sourcePointer')==pointer]
   check(bool(matches) and all(isinstance(x.get('originalPointers'),list) and bool(x['originalPointers']) for x in matches),prefix+'sourcePointer lacks provenance mapping '+str(pointer))
   check(all(q in rawpointers for match in matches for q in match.get('originalPointers',[])),prefix+'sourcePointer maps to nonexistent original pointer')
   check(pointer=='dataset://'+rid+'/nodes/'+str(i),prefix+'sourcePointer location mismatch')
   check(n.get('role') in {'system','user','assistant','tool','call','error'},prefix+'invalid node role')
   check(isinstance(n.get('sequence'),int) and n['sequence']>=0,prefix+'invalid sequence')
  for g in r.get('observation_labels',[]):
   check(g.get('category') in CATEGORIES,prefix+'unknown observation category')
   refs=g.get('evidenceRefs',[])
   if refs:check(valid_refs(t,refs),prefix+'invalid GOLD evidence reference')
   check(g.get('support_ceiling') in {'local_only','causal_proven','insufficient'},prefix+'support ceiling')
   if g.get('support_ceiling') in {'local_only','causal_proven'}:check(bool(refs),prefix+'supported Gold lacks evidence')
   check(g.get('recovered') in [True,False,None],prefix+'recovered enum')
   check(g.get('truth') in {'correct','incorrect','unknown'},prefix+'observation truth enum')
   check(type(g.get('human_supportable')) is bool,prefix+'human_supportable enum')
   if g.get('support_ceiling') in {'local_only','causal_proven'}:
    check(g.get('truth')=='correct' and g.get('human_supportable') is True,prefix+'supported label conflicts with truth/supportability')
   check(isinstance(g.get('forbidden_claims'),list),prefix+'forbidden_claims list')
   nid=g.get('nodeId');node=next((n for n in ns if n['id']==nid),None)
   if nid is not None:check(node is not None,prefix+'Gold nodeId missing')
   if g.get('step') is not None:check(node is not None and g['step']==node['sequence'],prefix+'Gold step/node disagreement')
   if g.get('toolCallId') is not None:check(node is not None and g['toolCallId']==node.get('toolCallId'),prefix+'Gold toolCallId/node disagreement')
  for v in r.get('candidate_reviews',[]):
   check(v.get('engine') in {'legacy','semantic','explicit'},prefix+'unknown candidate engine')
   check(isinstance(v.get('candidate_id'),str) and bool(v['candidate_id']),prefix+'candidate_id')
   expected=v.get('expected',{})
   for dim,allowed in DIMENSIONS.items():check(expected.get(dim) in allowed,prefix+'invalid five-dimensional expected '+dim)
   ct=v.get('input_trajectory',t)
   refs=candidate_refs(v)
   if refs and not valid_refs(ct,refs):
    check(expected.get('existence')=='invalid',prefix+'invalid candidate refs not declared as invalid existence')
   elif refs:check(expected.get('existence')=='valid',prefix+'valid candidate references incorrectly tagged')
   candidate=v.get('candidate',{})
   is_scope_ok=scope_ok(ct) and (not isinstance(candidate,dict) or candidate.get('scope',ct['scope'])==ct['scope']) and (not isinstance(candidate,dict) or candidate.get('inputDigest',ct['inputDigest'])==ct['inputDigest'])
   check(expected.get('source_scope')==('matched' if is_scope_ok else 'mismatched'),prefix+'source_scope expectation mismatch')
  inp=public.get(rid,{})
  check(set(inp)=={'canonical_trajectory_id','trajectory'},prefix+'public input includes oracle/envelope metadata')
  check(inp.get('trajectory')==t,prefix+'public input trajectory diverges')
  for p,k in iter_keys(t):check(k not in FORBIDDEN,prefix+'leaking structural input key '+p)
  # Decoding the original text field is necessary: a JSON string may hide labels.
  for n in ns:
   if isinstance(n.get('content'),str):
    try:embedded=json.loads(n['content'])
    except (ValueError,TypeError):continue
    for p,k in iter_keys(embedded):check(k not in FORBIDDEN,prefix+'embedded leaking input key '+p)
 for name,rs in splits.items():
  for r in rs:
   check(r.get('split')==name,name+' row split mismatch')
   found=next((c for c in canonical if c['canonical_trajectory_id']==r.get('canonical_trajectory_id')),None)
   check(found==r,name+' row is not exact canonical copy')
  check(len(rs)==len({r.get('canonical_trajectory_id') for r in rs}),name+' duplicates')
 check(sum(map(len,splits.values()))==len(canonical),'dev/test do not partition canonical')
 def keys(rs,kind):
  if kind in {'canonical_trajectory_id','template_family_id'}:return {r[kind] for r in rs}
  return {digest(content(r['trajectory']) if kind=='content' else skeleton(r['trajectory'])) for r in rs}
 intersections={k:sorted(keys(splits['dev'],k)&keys(splits['test'],k)) for k in ['canonical_trajectory_id','template_family_id','content','skeleton']}
 for k in ['canonical_trajectory_id','template_family_id','content']:check(not intersections[k],'cross-split leakage '+k)
 if intersections['skeleton']:warnings.append('Shared coarse skeletons require family-level explanation and pending human review; not proof of zero semantic leakage.')
 # These 180 retained views preserve per-source scope/coverage/candidate context.
 source_views_path=D/'data/source_views.jsonl'
 source_view_count=None
 if source_views_path.exists():
  views=rows(source_views_path);source_view_count=len(views)
  check(len(views)==180,'source view conservation failed: expected 180')
  expected_sources={(s['file'],str(s['source_id'])) for r in canonical for s in r['provenance']['sources']}
  seen_sources=set();bycanonical={r['canonical_trajectory_id']:r for r in canonical}
  for v in views:
   sr=v.get('source',{});identity=(sr.get('file'),str(sr.get('source_id')))
   check(identity not in seen_sources,'duplicate retained source view')
   seen_sources.add(identity)
   owner=bycanonical.get(v.get('canonical_trajectory_id'))
   check(owner is not None,'source view has no canonical owner')
   if not owner:continue
   check(v.get('split')==owner['split'] and v.get('template_family_id')==owner['template_family_id'],'source view split/family mismatch')
   check(digest(content(v['trajectory']))==digest(content(owner['trajectory'])),'source view content does not belong to canonical group')
   for g in v.get('observation_labels',[]):
    refs=g.get('evidenceRefs',[])
    if refs:check(valid_refs(v['trajectory'],refs),'retained source Gold references invalid')
   for p,k in iter_keys(v['trajectory']):check(k not in FORBIDDEN,'source view leaking structural key '+p)
  check(seen_sources==expected_sources,'source views do not match canonical provenance sources')
 else:check(False,'source_views.jsonl missing: cannot preserve original contexts')
 review_path=D/'review/human_review_log.json'
 if review_path.exists():
  log=read(review_path)
  check(log.get('status')=='pending' and log.get('signed_by') is None and log.get('signed_at') is None,'initial human log contains non-pending/signature state')
  entries=log.get('entries',[])
  check({e.get('case_id') for e in entries}==set(case_ids),'human review log case coverage differs')
  bycase={r['dataset_case_id']:r for r in canonical}
  for e in entries:
   check(e.get('status')=='pending' and e.get('signed_by') is None and e.get('signed_at') is None,'human log signature fabricated/non-pending')
   row=bycase.get(e.get('case_id'))
   if row:
    check(e.get('input_sha256')==digest(row['trajectory']),'human log input hash mismatch')
    check(e.get('gold_sha256')==digest(row['observation_labels']),'human log Gold hash mismatch')
 else:check(False,'human_review_log missing')
 before=read(D/'validation/FROZEN_before.json') if (D/'validation/FROZEN_before.json').exists() else {}
 check(before.get('passed') is True,'Frozen before check absent/failed')
 after=frozen_check('after') if frozen else read(D/'validation/FROZEN_after.json') if (D/'validation/FROZEN_after.json').exists() else None
 if frozen:check(after and after.get('passed') is True,'Frozen after check failed')
 if after is None:warnings.append('Run validate_dataset.py --frozen for final full Frozen Core verification.')
 result={'passed':not errors,'finalFrozenVerification':bool(after and after.get('passed')),'cases':len(canonical),'sourceViews':source_view_count,'splitCounts':{k:len(v) for k,v in splits.items()},'quadrants':dict(collections.Counter(r['quadrant'] for r in canonical)),'intersections':intersections,'retainedContractNegatives':negative,'errors':errors,'warnings':warnings,'scope':'dataset contract/Gold citations/oracle isolation/split checks; not complete platform TypeScript schema validation','networkRequests':0,'modelCalls':0}
 write('validation/VALIDATION_REPORT.json',result)
 return result

if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--frozen',action='store_true');args=parser.parse_args()
 result=validate(args.frozen);print(json.dumps(result,ensure_ascii=True,indent=2));sys.exit(0 if result['passed'] else 1)
