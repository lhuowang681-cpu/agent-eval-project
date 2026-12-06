"""Package this new dataset only, with a verifiable manifest; never old files."""
from common import *
import zipfile,re
def main():
 validation=read(D/'validation/VALIDATION_REPORT.json')
 assert validation['passed'] and validation['finalFrozenVerification']
 files=sorted(p for p in D.rglob('*') if p.is_file() and 'delivery' not in p.relative_to(D).parts and '__pycache__' not in p.parts and p.name!='DELIVERY_MANIFEST.json')
 signals=[]
 for p in files:
  try:s=p.read_text(encoding='utf-8-sig')
  except UnicodeDecodeError:continue
  for pattern in [r'\bsk-[A-Za-z0-9_-]{24,}\b',r'\bghp_[A-Za-z0-9]{30,}\b',r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----']:
   if re.search(pattern,s):signals.append(p.relative_to(D).as_posix())
 assert not signals,signals
 manifest={'kind':'offline diagnostic evaluation dataset, retrospective family isolated, no model runs','files':[{'path':p.relative_to(D).as_posix(),'bytes':p.stat().st_size,'sha256':filehash(p)} for p in files]}
 write('DELIVERY_MANIFEST.json',manifest)
 folder=D/'delivery';folder.mkdir(exist_ok=True);target=folder/'Agent_Diagnostic_Evaluation_Dataset_v1.zip'
 with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=8) as z:
  for p in files+[D/'DELIVERY_MANIFEST.json']:z.write(p,'diagnostic_eval_v1/'+p.relative_to(D).as_posix())
 with zipfile.ZipFile(target) as z:
  assert z.testzip() is None
  for r in manifest['files']:assert hashlib.sha256(z.read('diagnostic_eval_v1/'+r['path'])).hexdigest()==r['sha256']
 write('delivery/RECEIPT.json',{'zip':str(target),'bytes':target.stat().st_size,'sha256':filehash(target),'files':len(files)+1,'uncompressedBytes':sum(r['bytes'] for r in manifest['files']),'allEntryHashesVerified':True,'secretPatternSignals':signals,'historicalFilesModified':False,'inferenceCalls':0,'networkRequests':0})
 print(canon(read(folder/'RECEIPT.json')))
if __name__=='__main__':main()
