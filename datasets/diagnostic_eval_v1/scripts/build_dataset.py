"""Govern historical samples; never use the evaluated algorithm to author gold."""
from common import *
import re,itertools,collections,csv
SEM={'parameter_task_mismatch','answer_tool_mismatch','stale_information_use'}
FAMILY={'phase3-dev':'legacy_orders_runtime_contracts','phase3-replay':'legacy_orders_runtime_contracts','phase3-holdout':'legacy_orders_runtime_contracts','semantic-v1-dev':'legacy_orders_lookup_scaffold','semantic-v1-holdout':'legacy_orders_lookup_scaffold','system-review':'legacy_orders_lookup_scaffold','semantic-round2':'legacy_business_query_scaffold','acceptance40':'legacy_inventory_lookup_scaffold'}
NEUTRAL='Retrieve the requested entity information under the explicitly supplied constraints.'
DIAGNOSTIC_HINTS=('最终答对','最终答案正确','错误根因','工具错误','根因','归因','伪造','跨Thread','跨Case','候选','正确恢复','局部偏差','最终失败','tool failure fixture','Quality failure fixture')
def obj(s):
 try:r=json.loads(s);return r if isinstance(r,dict) else {}
 except (ValueError,TypeError):return {}
def revisions(name,row):
 r=copy.deepcopy(row);changes=[];base=ROOT/'local_checks'
 def log(p,before,after,reason):changes.append({'source':p.relative_to(ROOT).as_posix(),'source_sha256':filehash(p),'before':before,'after':after,'reason':reason,'authority':'historical_single_author_adjudication_not_new_human_signature'})
 if name=='semantic-round2':
  p=base/'2026-11-12_semantic_vnext_round2/data/LABEL_REVIEW.json'
  for change in read(p)['corrections']:
   if change['id']==r['id']:
    before=copy.deepcopy(r['gold'][change['goldIndex']]);r['gold'][change['goldIndex']].update({k:change[k] for k in ('supportable','automaticProofImplemented')});log(p,before,copy.deepcopy(r['gold'][change['goldIndex']]),change['reason'])
  p=base/'2026-11-12_semantic_vnext_round2/data/LABEL_ADDENDUM.json'
  for change in read(p)['additions']:
   if change['id']==r['id']:r['gold'].append(copy.deepcopy(change['additionalGold']));log(p,None,change['additionalGold'],change['reason'])
 if name=='acceptance40':
  p=base/'2026-11-14_real_acceptance/dataset/ADJUDICATION.json'
  for change in read(p)['addGold']:
   if change['id']==r['id']:r['gold'].append(copy.deepcopy(change['observation']));log(p,None,change['observation'],change['reason'])
  for change in read(p)['excludeUnsupportedGold']:
   if change['id']==r['id']:
    before=copy.deepcopy(r['gold']);r['gold']=[g for g in r['gold'] if g['kind']!=change['kind']];log(p,before,copy.deepcopy(r['gold']),change['reason'])
 return r,changes

def clean_trajectory(row,name):
 old=row['trajectory'];t=copy.deepcopy(old);changes=[]
 entitymap={};idmap={};callmap={}
 for i,n in enumerate(old['nodes']):idmap.setdefault(n['id'],'n'+str(i))
 for n in old['nodes']:
  if n.get('toolCallId'):callmap.setdefault(n['toolCallId'],'call'+str(len(callmap)))
 def clean_value(v):
  if isinstance(v,dict):
   z={}
   for k,a in v.items():
    if k in {'title','scenario','kind','explicitFailure','gold'}:continue
    if k in {'orderId','entityId','caseId','topicId','threadId','runId','operationId'} and isinstance(a,str):
     entitymap.setdefault(a,'entity'+str(len(entitymap)));z[k]=entitymap[a]
    else:z[k]=clean_value(a)
   return z
  if isinstance(v,list):return [clean_value(a) for a in v]
  return v
 for i,n in enumerate(t['nodes']):
  n['id']=idmap[n['id']];n['messageId']='message'+str(i) if n.get('messageId') else None
  parent=n.get('parentId');message_ids={z.get('messageId'):idmap[z['id']] for z in old['nodes'] if z.get('messageId')}
  n['parentId']=idmap.get(parent,message_ids.get(parent,'dangling_'+digest(parent)[:10])) if parent is not None else None
  n['toolCallId']=callmap.get(n.get('toolCallId'));n['traceId']=None;n['createdAt']=None
  n['sourcePointer']='dataset://pending/nodes/'+str(i)
  if 'errorSourcePointer' in n:n['errorSourcePointer']='dataset://pending/nodes/'+str(i)+'/error' if n['errorSourcePointer'] else None
  for field in ['content','arguments','error']:
   raw=n.get(field)
   if isinstance(raw,str):
    body=obj(raw)
    if body:
     body=clean_value(body)
     if name=='acceptance40' and n['role']=='user' and 'request' in body:body['request']=NEUTRAL
     if n['role']=='user':
      for key in ('task','request'):
       if isinstance(body.get(key),str) and any(word in body[key] for word in DIAGNOSTIC_HINTS):body[key]=NEUTRAL
     n[field]=json.dumps(body,ensure_ascii=False,sort_keys=True)
   elif isinstance(raw,dict):n[field]=clean_value(raw)
  # Quality fixture text contains the outcome instead of an actual task.
  if n['role']=='user' and isinstance(n['content'],str) and n['content'].startswith('Quality failure fixture'):n['content']=NEUTRAL
  if 'scope' in n:
   n['scope']={'runId':'r','caseId':'foreign','topicId':'t','threadId':None,'operationId':'op','traceIds':[]} if n['scope']!=old['scope'] else {'runId':'r','caseId':'c','topicId':'t','threadId':None,'operationId':'op','traceIds':[]}
  for field in ['content','arguments','error']:
   if old['nodes'][i].get(field)!=n.get(field):changes.append({'node':i,'field':field,'before_sha256':digest(old['nodes'][i].get(field)),'after_sha256':digest(n.get(field)),'reason':'canonical JSON/entity IDs or oracle prompt removal'})
 t['scope']={'runId':'r','caseId':'c','topicId':'t','threadId':None,'operationId':'op','traceIds':[]}
 task='\n'.join(n['content'] for n in t['nodes'] if n['role']=='user') or NEUTRAL
 t['evaluation']={'status':'unknown','score':None,'task':task,'expected':None,'actual':None,'criteria':None}
 t['trajectoryId']='pending';t['inputDigest']='pending'
 def refs(refs):
  out=[];byold={n['id']:n for n in old['nodes']};bynew={n['id']:n for n in t['nodes']}
  for r in refs or []:
   z=copy.deepcopy(r);oldid=z.get('nodeId');z['nodeId']=idmap.get(oldid,'missing_'+digest(oldid)[:8])
   if oldid in byold and z.get('field') in byold[oldid]:
    field=z['field'];quote=z.get('quote');before=fieldtext(byold[oldid].get(field));after=fieldtext(bynew[z['nodeId']].get(field))
    if isinstance(quote,str) and quote and quote in before and quote not in after:z['quote']=after
   out.append(z)
  return out
 return t,idmap,refs,changes

def refpairs(t,pairs,idmap):
 ns={n['id']:n for n in t['nodes']};out=[];missing=[]
 for oldid,field in pairs:
  node=idmap.get(oldid)
  if node in ns and field in ('content','arguments','error') and ns[node].get(field) is not None:
   out.append({'nodeId':node,'field':field,'quote':fieldtext(ns[node][field])})
  else:missing.append({'originalNodeId':oldid,'field':field})
 return out,missing

def oracle(name,r,t,idmap,convert):
 observations=[];candidates=[];label_limit=[]
 def add(category,comparison,refs,truth='correct',support=True,missing=None):
  ns={n['id']:n for n in t['nodes']};target_role='call' if category=='parameter_task_mismatch' else 'tool'
  pos=next((z['nodeId'] for z in refs if z['nodeId'] in ns and ns[z['nodeId']]['role']==target_role),None)
  node=ns.get(pos);valid=valid_refs(t,refs);supported=support is True and valid and scope_ok(t)
  observations.append({'observation_id':'o'+str(len(observations)),'category':category,'claimLevel':'observation','comparison':comparison,'nodeId':pos,'step':node['sequence'] if node else None,'toolCallId':node.get('toolCallId') if node else None,'evidenceRefs':refs if valid else [x for x in refs if valid_refs(t,[x])],'truth':truth,'human_supportable':support,'support_ceiling':'local_only' if supported and truth=='correct' else 'insufficient','recovered':None,'forbidden_claims':['unproven_root_cause','internal_module_ownership','recovered_implies_final_failure'],'missing_evidence_expectations':missing or []})
 if name.startswith('phase3'):
  labels=r['labels'];cats=labels['observationCategories']
  for cat in cats:
   tools=[n for n in t['nodes'] if n['role'] in ('tool','error') and (n.get('error') or obj(n['content']).get('success') is False)]
   # Location is from raw witness fields, never the evaluated classifier.
   n=tools[0] if len(tools)==1 else None
   refs=[{'nodeId':n['id'],'field':'error' if n.get('error') else 'content','quote':fieldtext(n['error'] if n.get('error') else n['content'])}] if n else []
   add(cat,None,refs,support=labels.get('ruleCanonicalSupported'))
  candidates=[{'engine':'legacy','candidate':copy.deepcopy(r['candidate']),'expected_overall_supported':labels.get('candidateSupported'),'authored_truth':labels.get('candidateCorrect')}]
 elif name.startswith('semantic-v1'):
  c=r['fixtureCandidate'];labels=r['labels']
  for o in c['observations']:
   truth=labels['candidateObservationTruth'].get(o['id']);refs=convert(o['evidenceRefs'])
   # Bad candidate citations do not erase a true observation in the full trace.
   if truth is True and not valid_refs(t,refs):
    fields={'parameter_task_mismatch':{'user':'content','call':'arguments'},'answer_tool_mismatch':{'tool':'content','assistant':'content'},'stale_information_use':{'tool':'content','assistant':'content'}}[o['category']]
    refs=[{'nodeId':n['id'],'field':fields[n['role']],'quote':fieldtext(n[fields[n['role']]])} for n in t['nodes'] if n['role'] in fields and n.get(fields[n['role']]) is not None]
   add(o['category'],o.get('comparison'),refs,'correct' if truth is True else 'incorrect' if truth is False else 'unknown',truth is True and scope_ok(t))
  if labels.get('explicitFailure'):
   for n in t['nodes']:
    if n['role']=='tool' and (n.get('error') or obj(n['content']).get('success') is False):add('execution_failure',None,[{'nodeId':n['id'],'field':'error' if n.get('error') else 'content','quote':fieldtext(n['error'] if n.get('error') else n['content'])}])
  candidates=[{'engine':'semantic','candidate':copy.deepcopy(c),'expected_overall_supported':any(labels['candidateSupported'].values()),'authored_truth':None}]
 elif name=='semantic-round2':
  for g in r['gold']:
   # Unknown root hypotheses cannot overwrite a separately adjudicated local fact.
   if g.get('claimLevel','observation')!='observation':continue
   refs,missing=refpairs(t,g['requiredRefs'],idmap);add(g['category'],g.get('comparison'),refs,g['truth'],g['supportable'],missing)
  if r['explicitFailure']:
   for n in t['nodes']:
    if n['role']=='tool' and (n.get('error') or obj(n['content']).get('success') is False):add('execution_failure',None,[{'nodeId':n['id'],'field':'error' if n.get('error') else 'content','quote':fieldtext(n['error'] if n.get('error') else n['content'])}])
  candidates=[{'engine':'semantic','candidate':copy.deepcopy(r['scriptedCandidate']),'expected_overall_supported':None,'authored_truth':None}]
 elif name=='acceptance40':
  for g in r['gold']:
   refs,missing=refpairs(t,g['evidenceScope'],idmap);comp={k:g[k] for k in ['key','expected','actual']} if g['kind'] in SEM else None
   add(g['kind'],comp,refs,missing=missing)
 elif name=='system-review':
  refs=convert(r['refs']);ns={n['id']:n for n in t['nodes']};failed=any(obj(ns[x['nodeId']]['content']).get('success') is False for x in refs if x['nodeId'] in ns)
  if failed and scope_ok(t):
   goldrefs=[{'nodeId':n['id'],'field':'content','quote':n['content']} for n in t['nodes'] if n['role']=='tool' and obj(n['content']).get('success') is False];add('execution_failure',None,goldrefs)
  candidates=[{'engine':'explicit','candidate':{'claimLevel':r['claim'],'evidenceRefs':copy.deepcopy(r['refs'])},'expected_overall_supported':r['expectedLocalAccepted'],'authored_truth':failed if r['claim']=='observation' else None}]
 for c in candidates:
  raw=c['candidate']
  if 'observations' in raw:
   raw['scope']=copy.deepcopy(t['scope']) if raw.get('scope')==r['trajectory']['scope'] else {**copy.deepcopy(t['scope']),'caseId':'foreign'}
   for ob in raw['observations']:ob['evidenceRefs']=convert(ob.get('evidenceRefs',[]))
  else:raw['evidenceRefs']=convert(raw.get('evidenceRefs',[]))
  c['candidate_id']='v'+str(len(label_limit));label_limit.append(c['candidate_id'])
 return observations,candidates

def finalize_candidate(c,t,obs):
 c=copy.deepcopy(c);v=c['candidate'];ns={n['id']:n for n in t['nodes']};refs=v.get('evidenceRefs',[]) if c['engine']!='semantic' else [r for o in v['observations'] for r in o['evidenceRefs']]
 existence='valid' if valid_refs(t,refs) else 'not_applicable' if not refs else 'invalid'
 identity=c['engine']!='semantic' or (v.get('scope')==t['scope'] and v.get('inputDigest')==t['inputDigest'])
 source='matched' if scope_ok(t) and identity else 'mismatched'
 local=None
 if c['engine']=='explicit':
  # Independent field witness oracle, no call to explicit_review.
  local=bool(obs) and existence=='valid' and source=='matched'
 elif c['engine']=='legacy':local=c['expected_overall_supported']
 else:
  good=[]
  for o in v['observations']:
   g=next((g for g in obs if g['category']==o['category'] and g.get('comparison')==o.get('comparison')),None)
   good.append(bool(g and g['truth']=='correct' and g['human_supportable'] is True and valid_refs(t,o['evidenceRefs']) and source=='matched' and o.get('claimLevel')=='observation'))
  local=any(good) if good else False
 c['expected']={'existence':existence,'source_scope':source,'local_support':'supported' if local is True else 'insufficient' if local is False else 'unknown','causal_support':'insufficient','global_coverage':'complete' if t['coverage']['complete'] else 'partial'}
 c['expected_provenance']='legacy_labels_plus_independent_reference/scope_checks; not evaluator predictions'
 if c['engine']=='semantic' and c['expected_overall_supported'] is None:c['expected_overall_supported']=local
 return c

def build():
 if not read(D/'validation/FROZEN_before.json')['passed']:raise RuntimeError('Initial freeze check required')
 existing=D/'review/human_review_log.json'
 if existing.exists() and any(x.get('signed_by') or x.get('status')!='pending' for x in read(existing)['entries']):raise RuntimeError('Signed/reviewed dataset is immutable; build a new version')
 catalog=read(ROOT/'local_checks/2026-12-04_dataset_audit/CATALOG.json');pool={};rawmap=[];oracle_meta=[]
 for entry in catalog:
  p=ROOT/entry['path'];source_rows=rows(p) if p.suffix=='.jsonl' else read(p)
  for raw in source_rows:
   name=entry['name'];r,rev=revisions(name,raw);t,idmap,convert,changes=clean_trajectory(r,name);obs,cands=oracle(name,r,t,idmap,convert)
   key=digest(content(t));origin_hash=digest(content(raw['trajectory']));source={'file':entry['path'],'source_id':raw['id'],'source_sha256':filehash(p),'source_set':name,'raw_content_hash':origin_hash,'label_revisions':rev,'input_transformations':changes}
   oracle_meta.append({'source':source,'metadata':{k:v for k,v in raw.items() if k!='trajectory'},'raw_evaluation':raw['trajectory']['evaluation'],'raw_user_text':[n['content'] for n in raw['trajectory']['nodes'] if n['role']=='user']})
   if key not in pool:pool[key]={'trajectory':t,'sources':[],'views':[],'families':set()}
   case=pool[key];case['sources'].append(source);case['families'].add(FAMILY[name]);case['views'].append({'source':source,'raw':r,'observations':obs,'candidates':cands,'node_mapping':idmap})
   rawmap.append({'source_file':entry['path'],'source_id':raw['id'],'raw_content_hash':origin_hash,'clean_content_hash':key})
 # Family unions by any canonical alias: never split an identical cleaned input.
 parent={v:v for v in FAMILY.values()}
 def find(x):
  while parent[x]!=x:x=parent[x]
  return x
 def union(a,b):
  a,b=find(a),find(b)
  if a!=b:parent[max(a,b)]=min(a,b)
 for case in pool.values():
  for f in case['families']:union(min(case['families']),f)
 cases=[];views=[]
 for k,g in sorted(pool.items()):
  cid='tr_'+k[:20];t=g['trajectory'];t['trajectoryId']=cid;t['scope']['caseId']='case_'+k[:20];t['scope']['runId']='run_'+k[:20];t['scope']['topicId']='topic_'+k[:20];t['scope']['operationId']='op_'+k[:20]
  for i,n in enumerate(t['nodes']):
   n['sourcePointer']='dataset://'+cid+'/nodes/'+str(i)
   if n.get('errorSourcePointer'):n['errorSourcePointer']=n['sourcePointer']+'/error'
   if 'scope' in n and n['scope'].get('caseId')!='foreign':n['scope']=copy.deepcopy(t['scope'])
  t['inputDigest']=digest({x:y for x,y in t.items() if x!='inputDigest'})
  gold=[];candidate_views=[];terminals=set();tags=[];conflicts=[]
  for view in g['views']:
   # Identity/content de-duplication is not permission to erase contract variants.
   vt,_,_,_=clean_trajectory(view['raw'],view['source']['source_set'])
   vt['trajectoryId']=cid;vt['scope']=copy.deepcopy(t['scope'])
   for i,n in enumerate(vt['nodes']):
    n['sourcePointer']='dataset://'+cid+'/nodes/'+str(i)
    if n.get('errorSourcePointer'):n['errorSourcePointer']=n['sourcePointer']+'/error'
    if 'scope' in n and n['scope'].get('caseId')!='foreign':n['scope']=copy.deepcopy(vt['scope'])
   vt['inputDigest']=digest({x:y for x,y in vt.items() if x!='inputDigest'})
   raw=view['raw'];status=raw['trajectory']['evaluation']['status'];terminals.add('success' if status in ('passed','success','completed') else 'failed' if status in ('failed','error','timeout') else 'unknown')
   for ob in view['observations']:
    ob=copy.deepcopy(ob);ob['label_source']={'file':view['source']['file'],'source_id':view['source']['source_id']}
    keyob=canon([ob['category'],ob.get('comparison'),ob['nodeId'],ob['truth'],ob['human_supportable']])
    if not any(x['_dedup']==keyob for x in gold):ob['_dedup']=keyob;gold.append(ob)
   for c in view['candidates']:
    c=copy.deepcopy(c)
    if c['engine']=='semantic':
     if c['candidate'].get('scope',{}).get('caseId')!='foreign':c['candidate']['scope']=copy.deepcopy(vt['scope'])
     c['candidate']['inputDigest']=vt['inputDigest']
    c['candidate_id']='cv_'+digest([view['source']['file'],view['source']['source_id'],c['candidate_id']])[:16]
    c['source']={'file':view['source']['file'],'source_id':view['source']['source_id']};c['input_trajectory']=vt;candidate_views.append(finalize_candidate(c,vt,view['observations']))
   views.append({'source':view['source'],'canonical_trajectory_id':cid,'trajectory':vt,'observation_labels':view['observations'],'candidate_ids':[c['candidate_id'] for c in candidate_views if c['source']['file']==view['source']['file'] and c['source']['source_id']==view['source']['source_id']]})
  meta=' '.join(str(v['raw'].get(q,'')) for v in g['views'] for q in ('scenario','kind','family','variant')).lower()
  success=all(v=='success' for v in terminals)
  def recovered_witness(ob):
   n=next((n for n in t['nodes'] if n['id']==ob.get('nodeId')),None)
   if not n:return None
   for later in t['nodes']:
    if later['role']=='tool' and later['sequence']>n['sequence'] and later.get('toolName')==n.get('toolName') and later.get('toolSource')==n.get('toolSource') and not later.get('error') and obj(later['content']).get('success') is True:
     call1=next((x for x in t['nodes'] if x['role']=='call' and x.get('toolCallId')==n.get('toolCallId')),None)
     call2=next((x for x in t['nodes'] if x['role']=='call' and x.get('toolCallId')==later.get('toolCallId')),None)
     if call1 and call2 and obj(call1.get('arguments'))==obj(call2.get('arguments')):return True
   return None
  semantic_fault=any(o['truth']=='correct' and o['category'] in SEM for o in gold)
  execution_gold=[o for o in gold if o['truth']=='correct' and o['category'] not in SEM]
  recovered=bool(execution_gold) and all(recovered_witness(o) is True for o in execution_gold) and not semantic_fault
  knownpositive=any(o['truth']=='correct' for o in gold)
  nested=any('history' in n['content'] or 'no timeout' in n['content'].lower() for n in t['nodes'] if n['role']=='tool')
  if not t['coverage']['complete']:tags.append('global_coverage_partial')
  if nested:quadrant='B_confounder_interference'
  elif recovered or (not knownpositive and (success or any(q in meta for q in ('normal','recovered')))):quadrant='C_normal_or_recovered'
  elif knownpositive:quadrant='A_active_fault'
  else:quadrant='D_incomplete_or_unproven'
  for i,o in enumerate(gold):
   o.pop('_dedup');o['observation_id']='obs'+str(i);o['recovered']=recovered_witness(o) if o['category'] not in SEM else False if o['truth']=='correct' else None
  # Contradictory labels remain visible, not silently preferred across distinct sources.
  sigs=collections.defaultdict(set)
  for o in gold:sigs[canon([o['category'],o['comparison'],o['nodeId']])].add(o['truth'])
  conflicts=[{'signature':s,'truths':sorted(v)} for s,v in sigs.items() if len(v)>1]
  if conflicts:
   for o in gold:
    if len(sigs[canon([o['category'],o['comparison'],o['nodeId']])])>1:o['truth']='unknown';o['support_ceiling']='insufficient'
  ids=[n['id'] for n in t['nodes']];issues=[]
  if len(ids)!=len(set(ids)):issues.append('duplicate_node_identity')
  if not scope_ok(t):issues.append('cross_scope_nodes')
  seq=[n['sequence'] for n in t['nodes']]
  if len(seq)!=len(set(seq)):issues.append('duplicate_sequence')
  if any(n.get('parentId') is not None and n['parentId'] not in set(ids) for n in t['nodes']):issues.append('dangling_parent')
  case={'schema_version':1,'dataset_case_id':cid,'canonical_trajectory_id':cid,'template_family_id':find(min(g['families'])),'split':None,'split_regime':'retrospective_family_isolated','quadrant':quadrant,'origin':'legacy_controlled_synthetic','tags':tags,'provenance':{'sources':g['sources'],'label_revisions':[x for z in g['sources'] for x in z['label_revisions']],'source_pointer_map':[{'nodeId':n['id'],'sourcePointer':n['sourcePointer'],'originalPointers':[v['raw']['trajectory']['nodes'][i].get('sourcePointer') for v in g['views']]} for i,n in enumerate(t['nodes'])],'label_conflicts':conflicts,'public_content_hash':k},'trajectory':t,'case_labels':{'task_terminal':'success' if terminals=={'success'} else 'unknown','legacy_evaluation_terminals':sorted(terminals),'has_unrecovered_fault':True if semantic_fault else False if recovered else None if execution_gold or not success else False,'trajectory_completeness':'complete' if t['coverage']['complete'] else 'partial','missing_evidence':t['coverage']['warnings'],'terminal_label_source':'historical_pass_only; failed_score_does_not_prove_task_failure','normal_or_recovered_authored':recovered or (not knownpositive and (success or any(q in meta for q in ('normal','recovered'))))},'observation_labels':gold,'candidate_reviews':candidate_views,'contract_violations_expected':issues}
  cases.append(case)
 # Freeze split before running any evaluated algorithm; exhaustive family subset balancing only.
 families=sorted({r['template_family_id'] for r in cases});choices=[]
 for size in range(1,len(families)):
  for fs in itertools.combinations(families,size):
   dev=[r for r in cases if r['template_family_id'] in fs];test=[r for r in cases if r['template_family_id'] not in fs]
   coverage=sum(len({r['quadrant'] for r in part}) for part in (dev,test));choices.append((-coverage,abs(len(dev)-len(test)),fs))
 if not choices:raise RuntimeError('All templates connected: cannot claim isolated two-way split')
 devfamilies=min(choices)[2]
 for r in cases:r['split']='dev' if r['template_family_id'] in devfamilies else 'test'
 # Public evaluator input is a separate projection with no oracle/metadata.
 jsonl('data/canonical.jsonl',cases);jsonl('data/dev.jsonl',[r for r in cases if r['split']=='dev']);jsonl('data/test.jsonl',[r for r in cases if r['split']=='test']);jsonl('data/inputs.jsonl',[{'canonical_trajectory_id':r['canonical_trajectory_id'],'trajectory':r['trajectory']} for r in cases])
 splits={r['canonical_trajectory_id']:(r['split'],r['template_family_id']) for r in cases}
 for v in views:v['split'],v['template_family_id']=splits[v['canonical_trajectory_id']]
 jsonl('data/source_views.jsonl',views)
 byhash={r['provenance']['public_content_hash']:r for r in cases}
 for r in rawmap:r['canonical_trajectory_id']=byhash[r['clean_content_hash']]['canonical_trajectory_id']
 write('oracle_restricted/case_metadata.json',{'shareWithModel':False,'records':oracle_meta});write('lineage/LINEAGE_MAP.json',{'records':rawmap,'source_rows':180,'raw_unique_content':len({x['raw_content_hash'] for x in rawmap}),'canonical_trajectories':len(cases),'evaluation_views':sum(len(r['candidate_reviews']) for r in cases),'dedup_unit':'post-clean ordered content; no identity fields; raw unique=171 preserved in lineage'})
 summary=[{'template_family_id':f,'business_meaning':f.replace('_',' '),'split':next(r['split'] for r in cases if r['template_family_id']==f),'trajectories':sum(r['template_family_id']==f for r in cases),'quadrants':dict(collections.Counter(r['quadrant'] for r in cases if r['template_family_id']==f))} for f in families]
 write('protocol/FAMILY_SPLIT.json',{'split_regime':'retrospective_family_isolated','split_description':'retrospective_family_isolated_split; historically observed, not blind','source_set_family_rules':FAMILY,'family_alias_unions':parent,'families':summary,'chosen_before_algorithm_evaluation':True,'rule':'shared source scaffold/constructor stays together, including all phase3 + replay; v1 dev+holdout+system grouped. Any canonical aliases union families. Unknown semantic independence requires human review.'})
 text('lineage/DEDUP_SUMMARY.md',f'# 血缘与去重\n\n180条源记录 → 171种原始去身份有序内容 → {len(cases)}条去提示/规范实体后的标准轨迹 → {sum(len(r["candidate_reviews"]) for r in cases)}条候选审核视图。没有新增rollout。所有合并alias、清洗变换与修标before/after在LINEAGE_MAP及每例provenance中。\n\n标准轨迹标签冲突未投票：记录冲突后置unknown并等待本人复核。候选坏引用保留为负例，不当Gold引用放行。\n')
 report='# 回顾性模板族划分\n\n按共享业务工具scaffold整体分桶，不按ID随机切。48例business.query与40例inventory.lookup各自整族，phase3开发/回放/holdout整族，v1开发/holdout与同构合同整族。优先整族，比例其次。不是未见集，仍需人工确认任务族定义。\n\n|族|split|轨迹|四象限|\n|---|---|---:|---|\n'
 for r in summary:report+=f'|{r["template_family_id"]}|{r["split"]}|{r["trajectories"]}|{r["quadrants"]}|\n'
 text('protocol/FAMILY_SPLIT_REPORT.md',report+'\n跨集完整内容、canonical id、族与粗结构交集由validation独立核查；不能靠无Hash交集保证语义独立。\n')
 write('protocol/BUILD_FREEZE.json',{'sources':{q['path']:filehash(ROOT/q['path']) for q in catalog},'data_hashes':{p.relative_to(D).as_posix():filehash(p) for p in (D/'data').glob('*.jsonl')},'stage2_mode':'pure offline consolidation','inference_calls':0,'network_requests':0})
 # Review export does not contain algorithm predictions.
 reviewrows=[]
 for r in sorted(cases,key=lambda r:(not bool(r['provenance']['label_revisions']),r['quadrant'],r['dataset_case_id'])):
  reviewrows.append({'case_id':r['dataset_case_id'],'family':r['template_family_id'],'split':r['split'],'quadrant':r['quadrant'],'origin':r['origin'],'task':r['trajectory']['evaluation']['task'],'revised_labels':len(r['provenance']['label_revisions']),'task_terminal':r['case_labels']['task_terminal'],'observations':canon(r['observation_labels']),'candidate_five_dimensional_expectations':canon([{k:c[k] for k in ['candidate_id','expected']} for c in r['candidate_reviews']]),'status':'pending','signed_by':'','signed_at':'','correction':''})
 p=D/'review/review_sheet.csv';p.parent.mkdir(exist_ok=True)
 with p.open('w',encoding='utf-8-sig',newline='') as f:w=csv.DictWriter(f,fieldnames=reviewrows[0]);w.writeheader();w.writerows(reviewrows)
 log=D/'review/human_review_log.json'
 pending={'dataset_version':'diagnostic_eval_v1','status':'pending','signed_by':None,'signed_at':None,'independent_human_gold':False,'entries':[{'case_id':r['dataset_case_id'],'input_sha256':digest(r['trajectory']),'gold_sha256':digest(r['observation_labels']),'status':'pending','signed_by':None,'signed_at':None,'corrections':[]} for r in cases]}
 if log.exists() and any(x.get('signed_by') for x in read(log)['entries']):raise RuntimeError('Do not overwrite human signatures')
 write('review/human_review_log.json',pending)
 print(canon({'raw':180,'raw_unique':171,'canonical':len(cases),'views':sum(len(r['candidate_reviews']) for r in cases),'families':summary}))
if __name__=='__main__':build()
