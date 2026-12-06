"""Offline dataset infrastructure. No algorithm implementation or network clients."""
from pathlib import Path
import json,hashlib,sys,copy,socket
D=Path(__file__).resolve().parents[1]
ROOT=D.parents[1]
AUDIT=ROOT/'audits/2026-12-05_diagnostic_dataset_stage1'
P=ROOT/'local_checks/2026-11-08_platform_audit/platform'
S=ROOT/'local_checks/2026-11-14_system_vnext'
def blocked(*a,**k):raise RuntimeError('OFFLINE_ONLY: sockets are prohibited')
socket.socket=blocked
socket.create_connection=blocked
sys.dont_write_bytecode=True
def canon(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(x):return hashlib.sha256(canon(x).encode()).hexdigest()
def filehash(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def rows(p):return [json.loads(l) for l in Path(p).read_text(encoding='utf-8-sig').splitlines() if l.strip()]
def write(p,x):
 p=D/p;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def jsonl(p,rs):
 p=D/p;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(''.join(canon(r)+'\n' for r in rs),encoding='utf-8')
def text(p,s):
 p=D/p;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(s,encoding='utf-8')
def frozen_check(stage):
 m=read(AUDIT/'FROZEN_ASSETS_SHA256.json');bad=[]
 for i,r in enumerate(m['files']):
  p=ROOT/r['path']
  if not p.is_file() or filehash(p)!=r['sha256']:bad.append(r['path'])
  if i%10000==0:print('Frozen check',stage,i,flush=True)
 result={'stage':stage,'files':len(m['files']),'mismatches':bad,'passed':not bad,'manifestSha256':filehash(AUDIT/'FROZEN_ASSETS_SHA256.json')}
 write('validation/FROZEN_'+stage+'.json',result)
 if bad:raise RuntimeError('Frozen Core modified: '+str(bad))
 return result
def algorithms():
 # Byte-identical snapshots make evaluation portable; provenance checks prevent substitution.
 for item in read(D/'source_snapshots/PROVENANCE.json'):
  assert filehash(D/'source_snapshots'/item['snapshot'])==item['sha256']
 sys.path.insert(0,str(D/'source_snapshots/platform_rules'))
 import adapter
 sys.path.insert(0,str(D/'source_snapshots'))
 from vnext.review import explicit_review
 from vnext.grouping import analyze
 from baseline.candidate.baseline import generate
 from baseline.candidate.review import review
 return adapter,generate,review,explicit_review,analyze
def fieldtext(v):return v if isinstance(v,str) else json.dumps(v,ensure_ascii=False,sort_keys=True,allow_nan=False)
def content(t):return [{k:n.get(k) for k in ['role','toolSource','toolName','content','arguments','error']} for n in t['nodes']]
def skeleton(t):return [{'role':n.get('role'),'toolSource':n.get('toolSource'),'toolName':n.get('toolName'),'contentType':type(n.get('content')).__name__,'argumentsType':type(n.get('arguments')).__name__,'errorType':type(n.get('error')).__name__} for n in t['nodes']]
def valid_refs(t,refs):
 ns={n['id']:n for n in t['nodes']}
 return bool(refs) and all(r.get('nodeId') in ns and r.get('field') in ('content','arguments','error') and isinstance(r.get('quote'),str) and bool(r['quote']) and r['quote'] in fieldtext(ns[r['nodeId']].get(r['field'])) for r in refs)
def scope_ok(t):return all(n.get('scope',t['scope'])==t['scope'] for n in t['nodes'])
def sig(o):
 cat=o.get('category')
 level=o.get('claimLevel','observation')
 if cat in ('parameter_task_mismatch','answer_tool_mismatch','stale_information_use'):return canon([cat,level,o.get('comparison')])
 return canon(['execution_failure',level,o.get('nodeId')])
