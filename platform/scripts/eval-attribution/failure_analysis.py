"""Report accepted five-dimension execution observations, never inferred root causes.

Pure local projection: does not enqueue tasks, call models, alter scores or write
database state. Historical unreviewed observations remain explicitly untrusted.
"""
import copy
import hashlib
import json
from pathlib import Path

from grouping import analyze, medoid
from review_five_dimensions import local_source_issue, local_witness

_CATEGORY = 'observed_execution_failure'
_COMPARISON_CATEGORIES = {'parameter_task_mismatch', 'answer_tool_mismatch', 'stale_information_use'}
_SCOPE_FIELDS = ('runId', 'caseId', 'threadId')


def _wire(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _hash(value):
    return hashlib.sha256(_wire(value).encode('utf-8')).hexdigest()


def _object(value):
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError):
        return {}


def _refs_valid(node, refs):
    if not isinstance(refs, list) or not refs:
        return False
    for ref in refs:
        if not isinstance(ref, dict) or ref.get('nodeId') != node['id']:
            return False
        field, quote = ref.get('field'), ref.get('quote')
        if field not in ('content', 'error', 'arguments') or not isinstance(quote, str) or not quote:
            return False
        value = node.get(field)
        body = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
        if quote not in body:
            return False
    return True


def _calls(trajectory, result):
    return [n for n in trajectory['nodes'] if n.get('role') == 'call'
            and n.get('toolCallId') == result.get('toolCallId')
            and n.get('toolName') == result.get('toolName')
            and n.get('toolSource') == result.get('toolSource')
            and n.get('sequence', -1) < result.get('sequence', -1)]


def _result_payload(node):
    # Match the shared provenance parser: formatting is not a new execution.
    return _wire([_object(node.get('content')) or node.get('content'), node.get('error')])


def _recovered(trajectory, node, call):
    """Only a later paired success for the same tool and exact arguments counts."""
    arguments = call.get('arguments')
    parsed = _object(arguments)
    # Ambiguous/missing arguments must not be treated as matching empty targets.
    if not parsed:
        return None
    for later in trajectory['nodes']:
        body = _object(later.get('content'))
        if later.get('role') != 'tool' or later.get('sequence', -1) <= node['sequence']:
            continue
        if (later.get('toolName'), later.get('toolSource')) != (node.get('toolName'), node.get('toolSource')):
            continue
        if not (body.get('success') is True or body.get('ok') is True) or later.get('error'):
            continue
        calls = _calls(trajectory, later)
        # JSON booleans/numbers are distinct targets. Python dict equality would
        # incorrectly treat {"id": true} as the same arguments as {"id": 1}.
        if len(calls) == 1 and _wire(_object(calls[0].get('arguments'))) == _wire(parsed):
            siblings = [n for n in trajectory['nodes'] if n.get('role') == 'tool'
                        and n.get('toolCallId') == later.get('toolCallId')
                        and n.get('toolName') == later.get('toolName')
                        and n.get('toolSource') == later.get('toolSource')]
            consistent = all(_result_payload(n) == _result_payload(later) for n in siblings)
            if consistent and later.get('scope', trajectory['scope']) == trajectory['scope']:
                return True
    return False if trajectory.get('coverage', {}).get('complete') is True else None


def _task_result(trajectory):
    status = trajectory.get('evaluation', {}).get('status')
    if status in ('passed', 'success'):
        return 'passed'
    if status in ('failed', 'error', 'timeout'):
        return 'failed'
    return 'unknown'


def _same_fact(left, right):
    """References may be merged, but every other bounded fact field must agree."""
    return (isinstance(right, dict)
            and _wire({k: v for k, v in left.items() if k != 'evidenceRefs'})
            == _wire({k: v for k, v in right.items() if k != 'evidenceRefs'}))


def _review_matches(observation, review):
    return (isinstance(review, dict) and review.get('decision') == 'supported'
            and review.get('existence') == 'valid'
            and review.get('source') == 'known_with_partial_trace'
            and review.get('localSupport') == 'supported'
            and review.get('causalSupport') == 'insufficient'
            and isinstance(review.get('observations'), list)
            and any(_same_fact(observation, accepted) for accepted in review['observations']))


def _semantic_witness(trajectory, observation):
    """Recheck a bounded comparison against raw fields at the report boundary."""
    from semantic_review import review_semantic
    proposal = {k: copy.deepcopy(v) for k, v in observation.items()
                if k in ('category', 'claimLevel', 'summary', 'evidenceRefs', 'comparison')}
    proposal['id'] = 'report-recheck'
    envelope = {'schemaVersion': 1, 'scope': copy.deepcopy(trajectory['scope']),
                'inputDigest': trajectory['inputDigest'], 'decision': 'candidates',
                'observations': [proposal]}
    audited = review_semantic(trajectory, envelope)
    return any(o['category'] == observation['category']
               and o.get('nodeId') == observation.get('nodeId')
               and _wire(o.get('comparison')) == _wire(observation.get('comparison'))
               for o in audited['observations'])


def _event_text(trajectory):
    # Deterministic source context, rather than one constant string per tool.
    # This stays in the local report and is never sent to a model.
    return '\n'.join(str(n.get('content', '')) + '\n' + str(n.get('arguments') or '')
                     for n in trajectory['nodes'])[:16000]


def to_events(trajectory, diagnostic, environment=None):
    """Return events plus skipped/error audit entries; reject unknown contracts."""
    result = {'events': [], 'skipped': [], 'errors': []}
    if environment is not None and (not isinstance(environment, str) or not environment.strip()):
        result['errors'].append({'code': 'invalid_environment'})
        return result
    if not isinstance(trajectory, dict) or not isinstance(diagnostic, dict):
        result['errors'].append({'code': 'invalid_input'})
        return result
    audit = diagnostic.get('audit')
    if not isinstance(audit, dict) or audit.get('reviewVersion') != 2 or audit.get('engine') != 'five_dimensions':
        old_observations = diagnostic.get('observations')
        result['skipped'].append({'code': 'legacy_unreviewed', 'observations': len(old_observations) if isinstance(old_observations, list) else 0})
        return result
    if (diagnostic.get('schemaVersion') != 1 or trajectory.get('schemaVersion') != 1
            or not trajectory.get('inputDigest')
            or diagnostic.get('inputDigest') != trajectory.get('inputDigest')
            or diagnostic.get('trajectoryId') != trajectory.get('trajectoryId')
            or diagnostic.get('scope') != trajectory.get('scope')
            or diagnostic.get('jobExecution', {}).get('status') != 'completed'):
        result['errors'].append({'code': 'diagnostic_identity_or_execution_mismatch'})
        return result
    scope = trajectory.get('scope', {})
    nodes, observations, reviews = trajectory.get('nodes'), diagnostic.get('observations'), audit.get('reviews')
    if (not isinstance(nodes, list) or len(nodes) > 500 or not isinstance(observations, list)
            or len(observations) > 1000 or not isinstance(reviews, list)
            or any(not scope.get(k) for k in ('runId', 'caseId')) or 'threadId' not in scope):
        result['errors'].append({'code': 'invalid_report_input_shape'})
        return result
    if any(not isinstance(n, dict) or not isinstance(n.get('id'), str)
           or type(n.get('sequence')) is not int or n['sequence'] < 0 for n in nodes):
        result['errors'].append({'code': 'invalid_nodes'})
        return result
    by_id = {n['id']: n for n in nodes}
    if len(by_id) != len(nodes) or any(n.get('scope', scope) != scope for n in nodes):
        result['errors'].append({'code': 'ambiguous_or_cross_scope_nodes'})
        return result
    if len({n['sequence'] for n in nodes}) != len(nodes):
        result['errors'].append({'code': 'ambiguous_sequences'})
        return result
    seen = {}
    for index, observation in enumerate(observations):
        reason = None
        if not isinstance(observation, dict) or observation.get('category') not in {_CATEGORY, *_COMPARISON_CATEGORIES} or observation.get('claimLevel') != 'observation' or observation.get('moduleId') is not None:
            reason = 'unsupported_observation_contract'
        node = by_id.get(observation.get('nodeId')) if isinstance(observation, dict) else None
        accepted_reviews = [r for r in reviews if _review_matches(observation, r)]
        if reason is None and not accepted_reviews:
            reason = 'accepted_review_missing'
        if reason is None:
            # Production review_observations unions same-node accepted refs.
            # Match that union without borrowing a rejected review's quotation
            # or citations accepted for a different bounded proposition.
            allowed_refs = {_wire(ref) for review in accepted_reviews
                            for accepted in review['observations'] if _same_fact(observation, accepted)
                            for ref in accepted.get('evidenceRefs', [])}
            if any(_wire(ref) not in allowed_refs for ref in observation.get('evidenceRefs', [])):
                reason = 'accepted_review_reference_missing'
        if reason is None and any(r.get('global') != trajectory.get('coverage') for r in accepted_reviews):
            reason = 'review_coverage_mismatch'
        semantic = isinstance(observation, dict) and observation.get('category') in _COMPARISON_CATEGORIES
        runtime = bool(node and node.get('role') in ('assistant', 'error') and not semantic)
        if reason is None and not node:
            reason = 'unsupported_source_or_node'
        refs = observation.get('evidenceRefs', []) if isinstance(observation, dict) else []
        calls, source_warning = [], None
        if reason is None:
            if semantic:
                if not _semantic_witness(trajectory, observation):
                    reason = 'invalid_or_unproven_comparison'
            elif not _refs_valid(node, refs) or not any(local_witness(node, r['field']) for r in refs):
                reason = 'invalid_or_unproven_evidence'
            elif not runtime:
                issue, source_warning = local_source_issue(trajectory, node)
                if issue or node.get('role') != 'tool':
                    reason = issue or 'unsupported_source_or_node'
                else:
                    calls = _calls(trajectory, node)
        if reason:
            result['skipped'].append({'observationIndex': index, 'code': reason})
            continue
        # Identical duplicate result records of one call represent one event.
        same = [node] if runtime or semantic else [n for n in nodes if n.get('role') == 'tool' and n.get('toolCallId') == node['toolCallId'] and n.get('toolName') == node['toolName'] and n.get('toolSource') == node['toolSource'] and _result_payload(n) == _result_payload(node)]
        witness = min(same, key=lambda n: n['sequence'])
        event_id = _hash([scope[k] for k in _SCOPE_FIELDS] + [node.get('toolCallId'), witness['id'], observation['category'], observation.get('comparison')])
        envelope = _object(node.get('content'))
        failure = node.get('error') or {k: envelope[k] for k in ('error', 'message', 'code', 'status') if k in envelope}
        error_context = _hash(failure) if failure else _hash({'success': envelope.get('success'), 'ok': envelope.get('ok')})
        tool_name = node.get('toolName') or ('model.runtime' if runtime else 'agent.answer')
        event = {
            'eventId': event_id, 'runId': scope['runId'], 'caseId': scope['caseId'], 'threadId': scope['threadId'],
            'toolCallId': node.get('toolCallId'), 'nodeId': witness['id'],
            'traceId': node.get('traceId') or trajectory.get('trajectoryId'),
            'trajectoryId': trajectory.get('trajectoryId'), 'inputDigest': trajectory['inputDigest'],
            'signature': observation['category'], 'source': 'comparison' if semantic else 'runtime' if runtime else node['toolSource'], 'tool': tool_name,
            'operation': tool_name.split('____')[-1].split('.')[-1],
            'environment': environment, 'errorContext': _hash(observation['comparison']) if semantic else error_context,
            'recovered': _recovered(trajectory, node, calls[0]) if len(calls) == 1 and not semantic and not runtime else None,
            'taskResult': _task_result(trajectory),
            'severity': 1, 'severityKnown': False, 'evidenceQuality': 1,
            'text': _event_text(trajectory),
            'sourceWarnings': [source_warning] if source_warning else [],
            'evidenceRefs': copy.deepcopy(refs), 'rootCause': None, 'moduleId': None,
            'sourcePointers': [{**ref, 'sourcePointer': by_id[ref['nodeId']].get(
                'errorSourcePointer' if ref['field'] == 'error' else 'sourcePointer')}
                               for ref in refs],
        }
        # Quotations/summary choice does not change the identity of the failure.
        if event_id not in seen:
            seen[event_id] = event
        else:
            seen[event_id]['evidenceRefs'] = sorted({ _wire(r): r for r in seen[event_id]['evidenceRefs'] + refs }.values(), key=_wire)
            seen[event_id]['sourcePointers'] = sorted({_wire(r): r for r in seen[event_id]['sourcePointers'] + event['sourcePointers']}.values(), key=_wire)
    result['events'] = list(seen.values())
    return result


def build_report(items, environment=None):
    """Aggregate independent accepted events; preserve rejected/legacy audit indexes."""
    if not isinstance(items, list) or len(items) > 500:
        raise ValueError('Report requires at most 500 trajectory/diagnostic items')
    events, skipped, errors, audit_index = {}, [], [], []
    raw_events = 0
    occurrences = {}
    conflicted = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append({'itemIndex': index, 'code': 'invalid_item'})
            continue
        projected = to_events(item.get('trajectory'), item.get('diagnostic'), environment)
        skipped.extend({'itemIndex': index, **r} for r in projected['skipped'])
        errors.extend({'itemIndex': index, **r} for r in projected['errors'])
        diagnostic = item.get('diagnostic') if isinstance(item.get('diagnostic'), dict) else {}
        trajectory = item.get('trajectory') if isinstance(item.get('trajectory'), dict) else {}
        audit_index.append({'itemIndex': index, 'jobId': item.get('jobId'), 'engineRevision': item.get('engineRevision'), 'trajectoryId': trajectory.get('trajectoryId'), 'audit': copy.deepcopy(diagnostic.get('audit'))})
        for event in projected['events']:
            raw_events += 1
            event_id = event['eventId']
            occurrences[event_id] = occurrences.get(event_id, 0) + 1
            if event_id in conflicted:
                continue
            previous = events.get(event_id)
            if previous:
                a, b = ({k: v for k, v in e.items() if k not in ('evidenceRefs', 'sourcePointers')} for e in (previous, event))
                if a != b:
                    events.pop(event_id)
                    conflicted.add(event_id)
                    errors.append({'itemIndex': index, 'code': 'conflicting_event_identity', 'eventId': event_id})
                    continue
                previous['evidenceRefs'] = sorted({_wire(r): r for r in previous['evidenceRefs'] + event['evidenceRefs']}.values(), key=_wire)
                previous['sourcePointers'] = sorted({_wire(r): r for r in previous['sourcePointers'] + event['sourcePointers']}.values(), key=_wire)
            else:
                events[event_id] = event
    rows = list(events.values())
    groups = analyze(rows)
    for group in groups:
        members = [e for e in rows if all(group['pattern'][k] == e[k] for k in ('signature', 'source', 'tool', 'operation', 'errorContext')) and (environment is not None or group['pattern']['environment'].endswith(str((e['runId'], e['caseId'], e['threadId'], e['toolCallId'], e['eventId']))))]
        group['unknownRecoveryEvents'] = sum(e['recovered'] is None for e in members)
        known = [e for e in members if e['recovered'] is not None]
        group['knownRecoveryRate'] = sum(e['recovered'] is True for e in known) / len(known) if known else None
        group['severityKnown'] = False
        group['moduleId'] = None
        # External trace IDs may be reused. Preserve the exact selected event
        # and execution identity while retaining the frozen algorithm's IDs.
        selected = {'typical': members[medoid(members)],
                    'debug': max(members, key=lambda e:(e.get('evidenceQuality',0),e['severity'],e['eventId'])),
                    'worst': max(members, key=lambda e:(e['severity'],e['eventId']))}
        fields = ('eventId','trajectoryId','inputDigest','runId','caseId','threadId',
                  'toolCallId','nodeId','traceId','evidenceRefs','sourcePointers')
        group['representatives'] = {name:{k:copy.deepcopy(e[k]) for k in fields}
                                    for name,e in selected.items()}
    return {'schemaVersion': 1, 'summary': {'inputItems': len(items), 'rawAcceptedEvents': raw_events, 'uniqueEvents': len(rows), 'duplicateAcceptedEvents': sum(n - 1 for k, n in occurrences.items() if k not in conflicted), 'conflictingAcceptedEvents': sum(n for k, n in occurrences.items() if k in conflicted), 'conflictingEventIdentities': len(conflicted), 'executionTasks': len({(e['runId'], e['caseId'], e['threadId']) for e in rows}), 'distinctBusinessCaseIds': len({e['caseId'] for e in rows}), 'patterns': len(groups), 'skipped': len(skipped), 'errors': len(errors)}, 'events': rows, 'groups': groups, 'skipped': skipped, 'errors': errors, 'auditIndex': audit_index, 'rootCause': None, 'moduleId': None, 'algorithmSha256': hashlib.sha256(Path(__file__).with_name('grouping.py').read_bytes()).hexdigest(), 'limitations': ['Only accepted five-dimension observations are counted; old results are legacy_unreviewed. Event units include distinct execution/comparison categories.', 'Task result is the recorded evaluation outcome, not proof of causal impact.', 'Severity=1 is an explicitly unknown baseline placeholder, not measured severity.', 'Missing environment is conservatively isolated, not inferred to be the same environment.', 'Recovery is unknown without adequate matching later success or complete trace; historical recoveryRate uses all events, knownRecoveryRate excludes unknowns.', 'Error context is a hash of the failure envelope; raw error text and diagnostic summaries are not grouping truth.', 'Representative text uses bounded tool/failure facts, not an independently verified semantic representativeness score.']}
