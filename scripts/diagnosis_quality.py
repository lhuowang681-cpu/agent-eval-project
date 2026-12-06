"""Offline, read-only regression for the explicit-observation reviewer.

Never imports the historical evaluator's main, writes its dataset, invokes a
model, or starts services. UNKNOWN truth remains separate from known false.
"""
from __future__ import annotations
import argparse
import collections
import contextlib
import copy
import csv
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import socket
import sys
import time

REPO = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True

def no_network(*args, **kwargs):
    raise RuntimeError('diagnosis_quality is offline; sockets prohibited')

socket.socket = no_network
socket.create_connection = no_network

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def rows(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]

def canon(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')

@contextlib.contextmanager
def engine_context(modules):
    saved = {name: sys.modules.get(name) for name in modules}
    sys.modules.update(modules)
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value

def load_engine(folder):
    """Load each engine's own adapter/rules/reviewer; avoid module-name leakage."""
    names = ['rules_pure', 'adapter', 'evidence_review']
    saved = {name: sys.modules.get(name) for name in names}
    for name in names:
        sys.modules.pop(name, None)
    sys.path.insert(0, str(folder))
    try:
        modules = {name: importlib.import_module(name) for name in names}
    finally:
        sys.path.pop(0)
        for name, value in saved.items():
            if value is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value
    return modules

def load_metrics(dataset):
    # Definitions only: the module main and common.algorithms() are never called.
    sys.path.insert(0, str(dataset / 'scripts'))
    try:
        spec = importlib.util.spec_from_file_location('_diagnosis_dataset_metrics_readonly', dataset / 'scripts/evaluate_deterministic.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.pop(0)

def assess_method(case, predictions, metrics):
    # Explicit dedup matches the historical per-trajectory method denominator.
    unique = {}
    for prediction in predictions:
        normalized = metrics.normalize(prediction, case['trajectory'])
        unique.setdefault(metrics.sig(normalized), prediction)
    return metrics.assess(case, list(unique.values()))

def summarize(cases, records, name):
    denominator = claims = correct = wrong = unknown = targets = hits = covered = positive = 0
    support_failures = abstentions = execution_errors = bc = bc_wrong = bc_unknown = bc_union = 0
    predicted_cases = fully_correct_cases = 0
    times = []
    for case, record in zip(cases, records):
        denominator += 1
        assessment = record['assessment'][name]
        errors = name in record['errors']
        outputs = assessment['claims']
        claims += len(outputs)
        correct += sum(p['truth'] == 'correct' for p in outputs)
        wrong += sum(p['truth'] == 'incorrect' for p in outputs)
        unknown += sum(p['truth'] == 'unknown' for p in outputs)
        support_failures += sum(not p['independent_support'] for p in outputs)
        pos = set(assessment['positive_signatures'])
        found = set(assessment['matched_signatures'])
        targets += len(pos)
        hits += len(pos & found)
        positive += bool(pos)
        covered += bool(pos & found)
        predicted_cases += bool(outputs)
        fully_correct_cases += bool(outputs) and bool(pos) and pos <= found and all(p['truth'] == 'correct' for p in outputs)
        execution_errors += errors
        abstentions += not outputs and not errors
        if case['quadrant'] in ('B_confounder_interference', 'C_normal_or_recovered'):
            bc += 1
            bad = any(p['truth'] == 'incorrect' for p in outputs)
            unsure = any(p['truth'] == 'unknown' for p in outputs)
            bc_wrong += bad
            bc_unknown += unsure
            bc_union += bad or unsure
        times.append(record['latency_ms'][name])
    ratio = lambda a, b: a / b if b else None
    return {
        'cases': denominator, 'claims': claims, 'correct': correct,
        'known_wrong': wrong, 'unknown': unknown,
        'precision_lower_bound': ratio(correct, claims),
        'precision_upper_bound': ratio(correct + unknown, claims),
        'judged_precision': ratio(correct, correct + wrong),
        'gold_observations': targets, 'matched_observations': hits,
        'recall': ratio(hits, targets), 'positive_cases': positive,
        'covered_positive_cases': covered, 'case_coverage': ratio(covered, positive),
        'case_prediction_count': predicted_cases, 'fully_correct_positive_cases': fully_correct_cases,
        'case_precision_lower_bound': ratio(fully_correct_cases, predicted_cases),
        'accepted_without_independent_support': support_failures,
        'abstentions': abstentions, 'execution_errors': execution_errors,
        'normal_or_recovered_cases': bc, 'known_false_positive_cases': bc_wrong,
        'unknown_output_cases': bc_unknown, 'known_fpr': ratio(bc_wrong, bc),
        'conservative_fpr_upper': ratio(bc_union, bc),
        'mean_local_ms': sum(times) / len(times) if times else None,
        'root_accuracy': None, 'root_recall': None,
    }

def evaluate(cases, old_modules, new_modules, wrapper, metrics):
    result = []
    for case in cases:
        t = copy.deepcopy(case['trajectory'])
        before = canon(t)
        outputs = {}
        errors = {}
        latencies = {}
        old_reviewed = None
        start = time.perf_counter()
        try:
            with engine_context(old_modules):
                raw = old_modules['adapter'].analyze(t)
            latencies['old_rules'] = (time.perf_counter() - start) * 1000
            outputs['old_rules'] = raw['observations']
            start = time.perf_counter()
            with engine_context(old_modules):
                old_reviewed = old_modules['adapter'].analyze_reviewed(t)
            outputs['old_reviewed_legacy_contract'] = old_reviewed['observations']
        except Exception as ex:
            outputs['old_rules'] = []
            outputs['old_reviewed_legacy_contract'] = []
            errors['old_rules'] = type(ex).__name__
            errors['old_reviewed_legacy_contract'] = type(ex).__name__
        elapsed = (time.perf_counter() - start) * 1000
        latencies.setdefault('old_rules', elapsed)
        latencies['old_reviewed_legacy_contract'] = elapsed
        start = time.perf_counter()
        reviews = None
        new_raw = None
        try:
            with engine_context(new_modules):
                new_raw = new_modules['adapter'].analyze(t)
                reviews = wrapper.review_observations(t, new_raw['observations'])
            outputs['new_default'] = reviews['observations']
        except Exception as ex:
            outputs['new_default'] = []
            errors['new_default'] = type(ex).__name__
        latencies['new_default'] = (time.perf_counter() - start) * 1000
        assert canon(t) == before, 'Evaluator mutated trajectory'
        assessment = {name: assess_method(case, predictions, metrics) for name, predictions in outputs.items()}
        old_correct = set(assessment['old_rules']['matched_signatures'])
        new_correct = set(assessment['new_default']['matched_signatures'])
        old_supported = set(assessment['old_rules']['supported_signatures'])
        new_supported = set(assessment['new_default']['supported_signatures'])
        result.append({
            'canonical_trajectory_id': case['canonical_trajectory_id'],
            'dataset_case_id': case.get('dataset_case_id'), 'split': case['split'],
            'quadrant': case['quadrant'], 'template_family_id': case['template_family_id'],
            'provenance_sources': case.get('provenance', {}).get('sources', []),
            'outputs': outputs, 'assessment': assessment, 'errors': errors,
            'latency_ms': latencies, 'five_dimension_review': reviews,
            'old_reviewed_diagnostic': old_reviewed, 'new_rule_diagnostic': new_raw,
            'lost_old_correct_signatures': sorted(old_correct - new_correct),
            'lost_old_independently_supported_signatures': sorted(old_supported - new_supported),
        })
    return result

def native_candidates(cases, wrapper):
    output = []
    for case in cases:
        for view in case['candidate_reviews']:
            original = view['candidate']
            t = view.get('input_trajectory', case['trajectory'])
            if view['engine'] == 'explicit':
                # Native fixtures authored a claim+refs, not a 14-category claim.
                proposal = {
                    'category': 'observed_execution_failure',
                    'moduleId': original.get('moduleId'),
                    'claimLevel': original.get('claimLevel', 'observation'),
                    'summary': 'Authored bounded execution claim; subtype and causal owner unknown.',
                    'evidenceRefs': copy.deepcopy(original.get('evidenceRefs', [])),
                }
            else:
                # Preserve other contracts as compatibility probes, not native quality.
                proposal = copy.deepcopy(original)
            before = canon(t)
            start = time.perf_counter()
            actual = wrapper.review_observations(t, [proposal])
            assert canon(t) == before
            accepted = bool(actual['observations'])
            output.append({
                'candidate_id': view['candidate_id'], 'engine': view['engine'],
                'canonical_trajectory_id': case['canonical_trajectory_id'],
                'source': view.get('source'), 'split': case['split'],
                'expected': view['expected'],
                'expected_overall_supported': view['expected_overall_supported'],
                'proposal_sent_to_wrapper': proposal, 'review': actual,
                'accepted': accepted, 'local_ms': (time.perf_counter() - start) * 1000,
                'formal_native_comparison': view['engine'] == 'explicit',
                'note': 'Non-explicit contracts are compatibility probes, not native false-support denominators.',
            })
    return output

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset-root', type=Path, default=REPO / 'datasets/diagnostic_eval_v1')
    parser.add_argument('--output', type=Path, default=REPO / '.artifacts/diagnosis/explicit-review-regression')
    args = parser.parse_args()
    dataset = args.dataset_root.resolve()
    out = args.output.resolve()
    if out == dataset or dataset in out.parents:
        raise ValueError('Output must not be inside the immutable dataset')
    paths = [dataset / 'data/canonical.jsonl', dataset / 'data/source_views.jsonl', dataset / 'scripts/evaluate_deterministic.py', dataset / 'scripts/common.py']
    source_files = list((REPO / 'platform/scripts/eval-attribution').glob('*.py'))
    old_folder = dataset / 'source_snapshots/platform_rules'
    old_sources = list(old_folder.glob('*.py'))
    frozen = {str(path): sha(path) for path in paths + source_files + old_sources}
    criteria = REPO / 'experiments/protocols/ACCEPTANCE_CRITERIA.md'
    criteria_hash = sha(criteria)
    cases = rows(paths[0])
    source_views = rows(paths[1])
    assert len(cases) == 126 and len(source_views) == 180
    metrics = load_metrics(dataset)
    old_modules = load_engine(old_folder)
    new_folder = REPO / 'platform/scripts/eval-attribution'
    new_modules = load_engine(new_folder)
    sys.path.insert(0, str(new_folder))
    wrapper = importlib.import_module('review_five_dimensions')
    records = evaluate(cases, old_modules, new_modules, wrapper, metrics)
    by_id = {case['canonical_trajectory_id']: case for case in cases}
    view_cases = []
    for view in source_views:
        case = copy.deepcopy(by_id[view['canonical_trajectory_id']])
        case['trajectory'] = view['trajectory']
        case['observation_labels'] = view['observation_labels']
        case['source_view'] = view['source']
        view_cases.append(case)
    view_records = evaluate(view_cases, old_modules, new_modules, wrapper, metrics)
    for view, record in zip(source_views, view_records):
        record['source_view'] = view['source']
    candidates = native_candidates(cases, wrapper)
    assert len(candidates) == 140
    native = [record for record in candidates if record['engine'] == 'explicit']
    positive = [record for record in native if record['expected_overall_supported'] is True]
    negative = [record for record in native if record['expected_overall_supported'] is False]
    assert len(native) == 12 and len(positive) == 4 and len(negative) == 8
    native_gate = {'cases': 12, 'positive_cases': 4, 'negative_cases': 8,
                   'correct_accepts': sum(r['accepted'] for r in positive),
                   'correct_rejections': sum(not r['accepted'] for r in negative),
                   'false_support': sum(r['accepted'] for r in negative),
                   'false_gap': sum(not r['accepted'] for r in positive)}
    lost = [record for record in records if record['lost_old_correct_signatures']]
    supported_lost = [record for record in records if record['lost_old_independently_supported_signatures']]
    slice_summaries = {}
    selectors = {'all': lambda c: True, 'dev': lambda c: c['split'] == 'dev', 'test': lambda c: c['split'] == 'test'}
    for quadrant in sorted({case['quadrant'] for case in cases}):
        selectors[quadrant] = lambda c, q=quadrant: c['quadrant'] == q
    for name, select in selectors.items():
        inds = [i for i, case in enumerate(cases) if select(case)]
        slice_summaries[name] = {method: summarize([cases[i] for i in inds], [records[i] for i in inds], method)
                                 for method in ('old_rules', 'old_reviewed_legacy_contract', 'new_default')}
    reasons = collections.Counter()
    rejected_categories = collections.Counter()
    for record in records:
        for review in (record['five_dimension_review'] or {}).get('reviews', []):
            if review['decision'] != 'supported':
                rejected_categories[review['candidate'].get('category', 'invalid')] += 1
                reasons.update(review['issues'])
    old_all = slice_summaries['all']['old_rules']
    new_all = slice_summaries['all']['new_default']
    root_accepts = sum(o.get('moduleId') is not None or o.get('claimLevel') != 'observation'
                       for record in records for o in record['outputs']['new_default'])
    native_pass = native_gate['correct_accepts'] == 4 and native_gate['correct_rejections'] == 8
    checks = {
        'native_12_four_positive_eight_negative': native_pass,
        'no_lost_old_correct_local_observation': not lost,
        'no_lost_old_independently_supported_local_observation': not supported_lost,
        'no_new_known_wrong_observations': new_all['known_wrong'] <= old_all['known_wrong'],
        'no_accepted_unproven_module_or_root': root_accepts == 0,
        'no_new_execution_errors': new_all['execution_errors'] <= old_all['execution_errors'],
    }
    unchanged = all(sha(Path(path)) == value for path, value in frozen.items())
    if not unchanged:
        raise RuntimeError('Dataset or code changed during quality run; discard and rerun final frozen implementation')
    payload = {
        'mode': 'real local deterministic evaluation; no model/DB/network',
        'method_definitions': {'new_default': 'Historical result key: current explicit-only review, excluding enhanced comparison candidates. Full current pipeline uses scripts/diagnosis_experiments.py.'},
        'source_dataset': str(dataset), 'criteria_sha256': criteria_hash,
        'input_and_algorithm_hashes': frozen,
        'dataset_files_unchanged': unchanged, 'inference_calls': 0, 'api_cost': 0,
        'canonical_cases': 126, 'source_views': 180, 'candidate_views': 140,
        'slices': slice_summaries, 'native_explicit_12_gate': native_gate,
        'source_view_summaries_NOT_independent_cases': {method: summarize(view_cases, view_records, method) for method in ('old_rules', 'new_default')},
        'rejected_categories': dict(rejected_categories), 'rejection_reasons_nonexclusive': dict(reasons),
        'false_gap_old_correct_observations': sum(len(r['lost_old_correct_signatures']) for r in lost),
        'false_gap_old_independently_supported_observations': sum(len(r['lost_old_independently_supported_signatures']) for r in supported_lost),
        'lost_old_correct_cases': lost, 'lost_old_independently_supported_cases': supported_lost,
        'quality_gate_checks': checks, 'promotionGate': all(checks.values()),
        'limitations': [
            'Gate covers quality only; promotion still requires real PostgreSQL/service/contract/score-isolation acceptance.',
            'Dataset is retrospective single-author synthetic; UNKNOWN is not automatically false and receives no correct credit.',
            'Full 126-canonical result uses representative content; 180 source views are reported separately and not added to its denominator.',
            'Standalone five-dimensional reviewer judges bounded execution facts, not semantic comparison correctness or 14-way causal subtype.',
            'Recall is against existing, incomplete true observation labels. Root Accuracy/Recall are NA.',
        ],
        'case_results': records, 'source_view_results': view_records, 'candidate_results': candidates,
    }
    write(out / 'quality.json', payload)
    csv_rows = []
    for record in records:
        for method, a in record['assessment'].items():
            csv_rows.append({'canonical_trajectory_id': record['canonical_trajectory_id'], 'split': record['split'],
                             'quadrant': record['quadrant'], 'family': record['template_family_id'], 'method': method,
                             'claims': len(a['claims']), 'correct': sum(p['truth'] == 'correct' for p in a['claims']),
                             'known_wrong': sum(p['truth'] == 'incorrect' for p in a['claims']),
                             'unknown': sum(p['truth'] == 'unknown' for p in a['claims']),
                             'gold_targets': len(a['positive_signatures']), 'matched': len(a['matched_signatures']),
                             'lost_old_correct': len(record['lost_old_correct_signatures']),
                             'error': record['errors'].get(method), 'local_ms': record['latency_ms'][method]})
    with (out / 'quality-per-case.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=csv_rows[0])
        writer.writeheader()
        writer.writerows(csv_rows)
    write(out / 'quality-failures.json', {'gate': checks, 'lost_old_correct_cases': lost, 'native_failures': [r for r in native if r['accepted'] != r['expected_overall_supported']], 'rejected_categories': dict(rejected_categories)})
    print(canon({'promotionGate': payload['promotionGate'], 'checks': checks, 'native12': native_gate,
                 'old': old_all, 'new': new_all, 'output': str(out / 'quality.json')}))
    return 0 if payload['promotionGate'] else 2

if __name__ == '__main__':
    raise SystemExit(main())
