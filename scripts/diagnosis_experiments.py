"""Offline engineering ablations; frozen retrospective data, zero inference."""
import argparse
import collections
import copy
import hashlib
import json
from pathlib import Path
import sys
import time

import diagnosis_quality as q  # Blocks sockets for this entire process.

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'datasets/diagnostic_eval_v1'
ENGINE = ROOT / 'platform/scripts/eval-attribution'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / '.artifacts/diagnosis/convergence')
    args = parser.parse_args()
    out = args.output.resolve()
    if out == DATA or DATA in out.parents:raise ValueError('immutable dataset output forbidden')
    files = [p for p in DATA.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    files += list(ENGINE.glob('*.py'))
    files += [Path(__file__).resolve(), ROOT/'scripts/diagnosis_quality.py',
              ROOT/'experiments/protocols/CONVERGENCE_PLAN.md', ROOT/'experiments/protocols/ACCEPTANCE_CRITERIA.md']
    frozen = {str(p.relative_to(ROOT)): q.sha(p) for p in files}
    cases = q.rows(DATA / 'data/canonical.jsonl')
    metrics = q.load_metrics(DATA)
    sys.path.insert(0, str(ENGINE))
    import adapter
    import comparison_rules
    from review_five_dimensions import review_observations, explicit_review
    from semantic_review import review_semantic
    from evidence_review import review_candidate
    from failure_analysis import build_report
    from grouping import analyze
    names = ('original_rules','enhanced_candidates','explicit_reviewed','enhanced_reviewed')
    records, report_items = [], []
    for case in cases:
        t = copy.deepcopy(case['trajectory']); before = q.canon(t)
        outputs, errors, latencies = {}, {}, {}
        raw = adapter.analyze(t)
        start = time.perf_counter();outputs['original_rules'] = adapter.analyze(t)['observations']
        latencies['original_rules'] = (time.perf_counter()-start)*1000
        start = time.perf_counter()
        proposals = comparison_rules.generate(t)
        outputs['enhanced_candidates'] = raw['observations'] + proposals['observations']
        latencies['enhanced_candidates'] = (time.perf_counter()-start)*1000 + latencies['original_rules']
        diagnostic = None
        for method, enabled in [('explicit_reviewed',False),('enhanced_reviewed',True)]:
            start = time.perf_counter()
            try:
                d = adapter.analyze_reviewed(t,engine='five_dimensions',include_comparisons=enabled)
                outputs[method] = d['observations']
                if enabled:diagnostic=d
            except Exception as error:
                outputs[method]=[];errors[method]=type(error).__name__
            latencies[method]=(time.perf_counter()-start)*1000
        if q.canon(t)!=before:raise RuntimeError('source mutated')
        assessment={m:q.assess_method(case,outputs[m],metrics) for m in names}
        record={'canonical_trajectory_id':case['canonical_trajectory_id'],'split':case['split'],
                'family':case['template_family_id'],'quadrant':case['quadrant'],
                'outputs':outputs,'assessment':assessment,'latency_ms':latencies,'errors':errors}
        record['new_correct_signatures']=sorted(set(assessment['enhanced_reviewed']['matched_signatures'])-set(assessment['original_rules']['matched_signatures']))
        record['lost_correct_signatures']=sorted(set(assessment['original_rules']['matched_signatures'])-set(assessment['enhanced_reviewed']['matched_signatures']))
        record['false_gap_signatures']=sorted(set(assessment['enhanced_candidates']['supported_signatures'])-set(assessment['enhanced_reviewed']['supported_signatures']))
        record['diagnostic']=diagnostic
        records.append(record)
        if diagnostic:report_items.append({'trajectory':t,'diagnostic':diagnostic,'jobId':case['canonical_trajectory_id']})
    slices={}
    for name, pred in {'all':lambda c:True,'dev':lambda c:c['split']=='dev','test':lambda c:c['split']=='test',
                       **{k:lambda c,k=k:c['quadrant']==k for k in {v['quadrant'] for v in cases}}}.items():
        inds=[i for i,c in enumerate(cases) if pred(c)]
        slices[name]={m:q.summarize([cases[i] for i in inds],[records[i] for i in inds],m) for m in names}
    # Fixed authored candidates are stress/replay data, never model predictions.
    candidate_records=[]
    for case in cases:
        for view in case['candidate_reviews']:
            t=copy.deepcopy(view.get('input_trajectory',case['trajectory']))
            candidate=copy.deepcopy(view['candidate']);engine=view['engine']
            old=None
            if engine=='semantic':current=review_semantic(t,candidate)
            else:
                if engine=='legacy':old=review_candidate(t,candidate)
                else:
                    old=explicit_review(t,candidate.get('evidenceRefs',[]),candidate.get('claimLevel'))
                    candidate={'category':'observed_execution_failure','summary':'Authored local observation',
                               'moduleId':None,**candidate}
                current=review_observations(t,[candidate])
            accepted=bool(current['observations'])
            gold=view['expected_overall_supported']
            candidate_records.append({'id':view['candidate_id'],'canonical_trajectory_id':case['canonical_trajectory_id'],
                'kind':engine,'trace':t,'candidate':candidate,'gold_supported':gold,'old':old,
                'current':current,'accepted':accepted,'false_support':accepted and gold is False,
                'false_gap':not accepted and gold is True})
    replay={}
    for name in ('legacy','explicit','semantic'):
        rows=[r for r in candidate_records if r['kind']==name]
        old_accept=lambda r: ((r.get('old') or {}).get('decision')=='supported' if name=='explicit'
                              else (r.get('old') or {}).get('support',{}).get('status')=='supported')
        replay[name]={'views':len(rows),'accepted':sum(r['accepted'] for r in rows),
            'gold_supported':sum(r['gold_supported'] is True for r in rows),
            'gold_rejected':sum(r['gold_supported'] is False for r in rows),
            'gold_unknown':sum(r['gold_supported'] is None for r in rows),
            'false_support':sum(r['false_support'] for r in rows),'false_gap':sum(r['false_gap'] for r in rows),
            'correct_acceptance_precision':sum(r['accepted'] and r['gold_supported'] is True for r in rows)/sum(r['accepted'] for r in rows) if any(r['accepted'] for r in rows) else None,
            'old_accepted':sum(old_accept(r) for r in rows) if name!='semantic' else None,
            'old_false_support':sum(old_accept(r) and r['gold_supported'] is False for r in rows) if name!='semantic' else None,
            'old_false_gap':sum(not old_accept(r) and r['gold_supported'] is True for r in rows) if name!='semantic' else None}
    report=build_report(report_items,'offline-regression')
    event_rows=q.rows(DATA/'data/grouping_events_v1.jsonl')
    original_events=[copy.deepcopy(r['raw_event']) for r in event_rows
                     for _ in r['provenance']['source_indices_zero_based']]
    group_report=analyze(original_events)
    if sum(g['uniqueEvents'] for g in group_report)!=len(event_rows):raise RuntimeError('event dedup failed')
    if any(g['rootCause'] is not None for g in group_report):raise RuntimeError('unproven root')
    live_trace_ids={e['traceId'] for e in report['events']}
    representatives_valid=all(g[key] in live_trace_ids for g in report['groups'] for key in ('typicalTrace','debugTrace','worstTrace'))
    if not representatives_valid:raise RuntimeError('representative identity missing')
    unchanged=all(q.sha(ROOT/p)==h for p,h in frozen.items())
    if not unchanged:raise RuntimeError('code/data changed during run; rerun after freeze')
    gates={'no_old_correct_observation_lost':not any(r['lost_correct_signatures'] for r in records),
           'known_wrong_not_increased':slices['all']['enhanced_reviewed']['known_wrong']<=slices['all']['original_rules']['known_wrong'],
           'no_execution_errors':not any(r['errors'] for r in records),
           'native_contracts':replay['explicit']['false_support']==0 and replay['explicit']['false_gap']==0,
           'causal_overreach':not any(o.get('moduleId') or o.get('claimLevel')!='observation' for r in records for o in r['outputs']['enhanced_reviewed']),
           'batch_representatives_traceable':representatives_valid}
    gates['batch_errors_only_deliberate_scope_negative_inputs'] = all(
        e['code']=='ambiguous_or_cross_scope_nodes'
        and any(n.get('scope',report_items[e['itemIndex']]['trajectory']['scope'])!=report_items[e['itemIndex']]['trajectory']['scope']
                for n in report_items[e['itemIndex']]['trajectory']['nodes'])
        for e in report['errors'])
    summary={'mode':'retrospective synthetic offline engineering evaluation',
             'inference_calls':0,'api_requests':0,'model_tokens':0,'model_cost':0,
             'real_llm_incremental_value':None,'root_accuracy':None,
             'cases':len(cases),'fixed_candidate_views':len(candidate_records),
             'hashes':frozen,'unchanged':unchanged,'slices':slices,'fixed_candidate_replay':replay,
             'new_correct_signatures':sum(len(r['new_correct_signatures']) for r in records),
             'lost_correct_signatures':sum(len(r['lost_correct_signatures']) for r in records),
             'false_gap_vs_supported_enhanced':sum(len(r['false_gap_signatures']) for r in records),
             'confirmed_batch':report['summary'],'grouping_dataset':{'raw_events':len(original_events),
             'unique_events':len(event_rows),'patterns':len(group_report)},
             'engineering_quality_gates':gates,'quality_pass':all(gates.values()),
             'notes':['Gold and split are retrospective single-author assets; human sign-off remains pending.',
                      'UNKNOWN outputs are separate from known errors; conservative precision includes all outputs.',
                      'Fixed candidate replay is not LLM inference and does not measure real model increment.',
                      'Legacy review validates a full old diagnosis, new review emits bounded local facts; compare claims with this distinction.',
                      'Local historical events in recovered traces are not final-failure root claims.']}
    q.write(out/'summary.json',summary)
    q.write(out/'per-case.json',records)
    q.write(out/'fixed-candidates.json',candidate_records)
    q.write(out/'batch-report.json',report)
    q.write(out/'grouping-dataset.json',group_report)
    print(q.canon({'quality_pass':summary['quality_pass'],'slices_all':slices['all'],'replay':replay,
                  'new_correct':summary['new_correct_signatures'],'batch':report['summary']}))
    return 0 if summary['quality_pass'] else 2


if __name__=='__main__':raise SystemExit(main())
