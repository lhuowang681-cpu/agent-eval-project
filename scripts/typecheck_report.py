"""Compare native TypeScript receipts without conflating line shifts with bugs."""
import collections
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT/'docs/diagnosis/results'


def parse(path):
    records=[]
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        m=re.match(r'^(.*?)\((\d+),(\d+)\): error (TS\d+): (.*)',line)
        if m:
            message=re.sub(r'[A-Za-z]:[/\\][^"\n]*?(?:\.github-upload[/\\]agent-eval-project|agent-eval-type-audit-20261206[/\\]baseline)', '<repo>',m[5])
            records.append({'path':m[1].replace('\\','/'),'line':int(m[2]),'code':m[4],'message':message})
    return records


def main():
    baseline=parse(RESULTS/'typecheck-baseline-workspaces.txt')
    current=parse(RESULTS/'typecheck-current-workspaces-final.txt')
    key=lambda d:(d['path'],d['code'],d['message'])
    previous=collections.Counter(key(d) for d in baseline)
    added=[]
    for diagnostic in current:
        if previous[key(diagnostic)]:previous[key(diagnostic)]-=1
        else:added.append(diagnostic)
    paths=subprocess.check_output(['git','diff','083de37','--name-only'],cwd=ROOT,text=True,encoding='utf-8').splitlines()
    paths+=subprocess.check_output(['git','ls-files','--others','--exclude-standard'],cwd=ROOT,text=True,encoding='utf-8').splitlines()
    changed={p.removeprefix('platform/') for p in paths if p.startswith('platform/')}
    affected=[d for d in current if d['path'] in changed]
    receipt=json.loads((RESULTS/'typecheck-exit-codes.json').read_text(encoding='utf-8-sig'))
    critical_prefixes=('src/server/services/agentEvalAttribution/','src/server/services/agentEvalRun/',
                       'src/server/services/aiAgent/','src/server/routers/lambda/agentEvalExternal.ts',
                       'src/routes/(main)/eval/features/DiagnosisPanel/','packages/eval-rubric/')
    payload={'baseline_commit':'083de37','compiler':'TypeScript native preview (tsgo), noEmit',
             'baseline_diagnostics':len(baseline),'current_diagnostics':len(current),
             'baseline_errors_by_top_directory':dict(collections.Counter('/'.join(d['path'].split('/')[:3]) for d in baseline)),
             'current_errors_by_top_directory':dict(collections.Counter('/'.join(d['path'].split('/')[:3]) for d in current)),
             'unmatched_diagnostics':added,'diagnostics_in_changed_files':affected,
             'critical_chain_diagnostics':[d for d in current if d['path'].startswith(critical_prefixes)],
             'changed_critical_diagnostics':[d for d in affected if d['path'].startswith(critical_prefixes)],
             'all_project_passed':receipt['fullExit']==0 and not current,'fixed_small_core_exit':receipt['coreExit'],
             'compiler_exit_receipt':receipt,
             'method':'Same explicit workspace source mapping; compare path/code/message, ignoring line shifts.',
             'limitations':['Unmatched imported-SDK/ambient diagnostics require dependency-level review before assigning causality.',
                            'Full project errors remain; small-core exit 0 covers the original contracts/bridge/report test scope.',
                            'The original dependency junction produces additional mixed-workspace types; both raw receipts are retained.']}
    path=RESULTS/'typecheck-comparison.json'
    path.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:payload[k] for k in ['baseline_diagnostics','current_diagnostics','all_project_passed']}))
    print('changed_file_diagnostics',len(affected),'critical_chain_diagnostics',len(payload['critical_chain_diagnostics']))


if __name__=='__main__':main()
